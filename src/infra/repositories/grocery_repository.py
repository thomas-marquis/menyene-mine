import asyncio

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ...domain.entities.grocery_item import GroceryItem as GroceryItemEntity
from ...domain.entities.stats import GroceryCounts
from ...domain.ports.grocery_repository import GroceryRepositoryPort
from ..db import SessionFactory
from ..models.grocery_item import GroceryItem as GroceryItemModel


class GroceryRepositoryImpl(GroceryRepositoryPort):
    """SQLAlchemy implementation of GroceryItem repository."""

    def __init__(self, session: AsyncSession, session_factory: SessionFactory) -> None:
        self._session = session
        self._session_factory = session_factory

    async def create(self, grocery_item: GroceryItemEntity) -> GroceryItemEntity:
        """Create a new grocery item in the database."""
        grocery_item_model = GroceryItemModel(
            name=grocery_item.name,
            quantity=grocery_item.quantity,
            is_completed=(grocery_item.is_completed if grocery_item.is_completed is not None else False),
        )
        self._session.add(grocery_item_model)
        await self._session.commit()
        await self._session.refresh(grocery_item_model)
        return GroceryItemEntity(
            id=grocery_item_model.id,
            name=grocery_item_model.name,
            quantity=grocery_item_model.quantity,
            is_completed=grocery_item_model.is_completed,
            created_at=grocery_item_model.created_at,
            updated_at=grocery_item_model.updated_at,
        )

    async def get_by_id(self, grocery_item_id: int) -> GroceryItemEntity | None:
        """Get a grocery item by its ID."""
        result = await self._session.execute(select(GroceryItemModel).where(GroceryItemModel.id == grocery_item_id))
        grocery_item_model = result.scalar_one_or_none()
        if grocery_item_model is None:
            return None
        return GroceryItemEntity(
            id=grocery_item_model.id,
            name=grocery_item_model.name,
            quantity=grocery_item_model.quantity,
            is_completed=grocery_item_model.is_completed,
            created_at=grocery_item_model.created_at,
            updated_at=grocery_item_model.updated_at,
        )

    async def update(self, grocery_item: GroceryItemEntity) -> GroceryItemEntity | None:
        """Update an existing grocery item."""
        result = await self._session.execute(select(GroceryItemModel).where(GroceryItemModel.id == grocery_item.id))
        grocery_item_model = result.scalar_one_or_none()
        if grocery_item_model is None:
            return None

        if grocery_item.name is not None:
            grocery_item_model.name = grocery_item.name
        if grocery_item.quantity is not None:
            grocery_item_model.quantity = grocery_item.quantity
        if grocery_item.is_completed is not None:
            grocery_item_model.is_completed = grocery_item.is_completed
        await self._session.commit()
        await self._session.refresh(grocery_item_model)
        return GroceryItemEntity(
            id=grocery_item_model.id,
            name=grocery_item_model.name,
            quantity=grocery_item_model.quantity,
            is_completed=grocery_item_model.is_completed,
            created_at=grocery_item_model.created_at,
            updated_at=grocery_item_model.updated_at,
        )

    async def delete(self, grocery_item_id: int) -> bool:
        """Delete a grocery item by its ID."""
        result = await self._session.execute(select(GroceryItemModel).where(GroceryItemModel.id == grocery_item_id))
        grocery_item_model = result.scalar_one_or_none()
        if grocery_item_model is None:
            return False

        await self._session.delete(grocery_item_model)
        await self._session.commit()
        return True

    async def list_all(self, skip: int = 0, limit: int = 100) -> list[GroceryItemEntity]:
        """List all grocery items with pagination."""
        result = await self._session.execute(
            select(GroceryItemModel).order_by(GroceryItemModel.created_at.desc()).offset(skip).limit(limit)
        )
        grocery_items = result.scalars().all()
        return [
            GroceryItemEntity(
                id=gi.id,
                name=gi.name,
                quantity=gi.quantity,
                is_completed=gi.is_completed,
                created_at=gi.created_at,
                updated_at=gi.updated_at,
            )
            for gi in grocery_items
        ]

    async def count_all(self) -> int:
        """Count all grocery items."""
        return await self._count_all(self._session)

    async def count_by_completed(self, is_completed: bool) -> int:
        """Count grocery items by completion status."""
        return await self._count_by_completed(self._session, is_completed)

    async def get_counts(self) -> GroceryCounts:
        """Get (total, completed) counts, concurrently, each query on its own pooled session.

        A single AsyncSession cannot run concurrent operations on one asyncpg
        connection, so each count gets a short-lived session from the factory.
        """

        async def total() -> int:
            async with self._session_factory() as session:
                return await self._count_all(session)

        async def completed() -> int:
            async with self._session_factory() as session:
                return await self._count_by_completed(session, True)

        grocery_total, grocery_completed = await asyncio.gather(total(), completed())
        return GroceryCounts(total=grocery_total, completed=grocery_completed)

    async def _count_all(self, session: AsyncSession) -> int:
        result = await session.execute(select(GroceryItemModel))
        return len(result.scalars().all())

    async def _count_by_completed(self, session: AsyncSession, is_completed: bool) -> int:
        result = await session.execute(select(GroceryItemModel).where(GroceryItemModel.is_completed == is_completed))
        return len(result.scalars().all())
