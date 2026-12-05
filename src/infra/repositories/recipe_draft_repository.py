import asyncio
import json
from typing import cast

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from ...domain.entities.recipe import Recipe
from ...domain.entities.recipe_draft import RecipeDraft as RecipeDraftEntity
from ...domain.entities.recipe_draft import RecipeDraftContent, RecipeDraftStatus
from ...domain.entities.stats import DraftStats
from ...domain.ports.recipe_draft_repository import RecipeDraftRepositoryPort
from ..db import SessionFactory
from ..models.recipe_draft import RecipeDraft as RecipeDraftModel
from ..models.recipe_draft import RecipeDraftStatus as ModelRecipeDraftStatus


class RecipeDraftRepositoryImpl(RecipeDraftRepositoryPort):
    """SQLAlchemy implementation of RecipeDraft repository."""

    def __init__(self, session: AsyncSession, session_factory: SessionFactory) -> None:
        self._session = session
        self._session_factory = session_factory

    async def create(self, draft: RecipeDraftEntity) -> RecipeDraftEntity:
        """Create a new recipe draft in the database."""
        status_value = ModelRecipeDraftStatus(draft.status.value) if draft.status else ModelRecipeDraftStatus.DRAFT
        content = self._to_dict_content(draft.generated_content)
        draft_model = RecipeDraftModel(
            user_instruction=draft.user_instruction or "",
            generated_content=content or {},
            status=status_value,
            recipe_id=draft.recipe_id,
            error_message=draft.error_message,
            last_step=draft.last_step,
            include_meal_context=draft.include_meal_context,
        )
        self._session.add(draft_model)
        await self._session.commit()
        await self._session.refresh(draft_model)
        return self._to_entity(draft_model)

    async def get_by_id(self, draft_id: int) -> RecipeDraftEntity | None:
        """Get a recipe draft by its ID."""
        result = await self._session.execute(select(RecipeDraftModel).where(RecipeDraftModel.id == draft_id))
        draft_model = result.scalar_one_or_none()
        if draft_model is None:
            return None
        return self._to_entity(draft_model)

    async def update(self, draft: RecipeDraftEntity) -> RecipeDraftEntity | None:
        """Update an existing recipe draft."""
        result = await self._session.execute(select(RecipeDraftModel).where(RecipeDraftModel.id == draft.id))
        draft_model = result.scalar_one_or_none()
        if draft_model is None:
            return None

        if draft.user_instruction is not None:
            draft_model.user_instruction = draft.user_instruction
        if draft.generated_content is not None:
            draft_model.generated_content = dict(self._to_dict_content(draft.generated_content))
        if draft.status is not None:
            draft_model.status = ModelRecipeDraftStatus(draft.status.value)
        if draft.recipe_id is not None:
            draft_model.recipe_id = draft.recipe_id
        draft_model.error_message = draft.error_message
        draft_model.last_step = draft.last_step
        draft_model.include_meal_context = draft.include_meal_context

        await self._session.commit()
        await self._session.refresh(draft_model)
        return self._to_entity(draft_model)

    async def delete(self, draft_id: int) -> bool:
        """Delete a recipe draft by its ID."""
        result = await self._session.execute(select(RecipeDraftModel).where(RecipeDraftModel.id == draft_id))
        draft_model = result.scalar_one_or_none()
        if draft_model is None:
            return False

        await self._session.delete(draft_model)
        await self._session.commit()
        return True

    async def list_all(
        self, skip: int = 0, limit: int = 100, status: RecipeDraftStatus | None = None
    ) -> list[RecipeDraftEntity]:
        """List all recipe drafts with optional status filter and pagination."""
        query = select(RecipeDraftModel).order_by(RecipeDraftModel.created_at.desc())

        if status is not None:
            query = query.where(RecipeDraftModel.status == ModelRecipeDraftStatus(status.value))

        query = query.offset(skip).limit(limit)

        result = await self._session.execute(query)
        drafts = result.scalars().all()
        return [self._to_entity(r) for r in drafts]

    async def count_by_status(self, status: RecipeDraftStatus | None = None) -> int:
        """Count recipe drafts by status."""
        return await self._count_by_status(self._session, status)

    async def get_status_counts(self) -> DraftStats:
        """Get counts for all draft statuses, concurrently, each count on its own pooled session.

        A single AsyncSession cannot run concurrent operations on one asyncpg
        connection, so each count gets a short-lived session from the factory.
        """

        async def count(status: RecipeDraftStatus) -> int:
            async with self._session_factory() as session:
                return await self._count_by_status(session, status)

        draft_count, validated_count, rejected_count, generating_count, failed_count = await asyncio.gather(
            count(RecipeDraftStatus.DRAFT),
            count(RecipeDraftStatus.VALIDATED),
            count(RecipeDraftStatus.REJECTED),
            count(RecipeDraftStatus.GENERATING),
            count(RecipeDraftStatus.FAILED),
        )
        total = draft_count + validated_count + rejected_count + generating_count + failed_count
        return DraftStats(
            total_count=total,
            draft_count=draft_count,
            validated_count=validated_count,
            rejected_count=rejected_count,
            generating_count=generating_count,
            failed_count=failed_count,
        )

    async def update_last_step_and_notify(self, draft_id: int, last_step: str) -> None:
        """Update last_step and fire pg_notify on draft_events in the same transaction."""
        result = await self._session.execute(select(RecipeDraftModel).where(RecipeDraftModel.id == draft_id))
        draft_model = result.scalar_one_or_none()
        if draft_model is None:
            return
        draft_model.last_step = last_step
        payload = json.dumps({"draft_id": draft_id, "type": "progress", "step": last_step})
        await self._session.execute(text("SELECT pg_notify('draft_events', :payload)"), {"payload": payload})
        await self._session.commit()

    async def _count_by_status(self, session: AsyncSession, status: RecipeDraftStatus | None) -> int:
        query = select(func.count(RecipeDraftModel.id))

        if status is not None:
            query = query.where(RecipeDraftModel.status == ModelRecipeDraftStatus(status.value))

        result = await session.execute(query)
        return result.scalar_one() or 0

    def _to_entity(self, model: RecipeDraftModel) -> RecipeDraftEntity:
        return RecipeDraftEntity(
            id=model.id,
            user_instruction=model.user_instruction,
            generated_content=cast(RecipeDraftContent, model.generated_content),
            status=RecipeDraftStatus(model.status),
            created_at=model.created_at,
            updated_at=model.updated_at,
            recipe_id=model.recipe_id,
            error_message=model.error_message,
            last_step=model.last_step,
            include_meal_context=model.include_meal_context,
        )

    def _to_dict_content(self, content: Recipe | RecipeDraftContent | None) -> RecipeDraftContent:
        """
        Convert Recipe entity or dict to dict for database storage.

        Args:
            content: Recipe entity or dict

        Returns:
            Dictionary representation for database storage
        """
        if content is None:
            return {}
        if isinstance(content, Recipe):
            return {
                "title": content.title,
                "summary": content.summary,
                "ingredients": content.ingredients,
                "instructions": content.instructions,
                "servings": content.servings,
                "prep_time": content.prep_time,
                "cook_time": content.cook_time,
                "difficulty": content.difficulty,
            }
        return content
