"""
Dependency Injection module.

Centralizes the creation and injection of dependencies throughout the application.
Uses FastAPI's Depends for automatic dependency injection.
"""

import asyncio
import json
from collections.abc import AsyncIterator
from contextvars import ContextVar
from typing import Annotated

from fastapi import Depends
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_mistralai import ChatMistralAI
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg import AsyncConnection
from psycopg.rows import dict_row
from sqlalchemy import select, text

from .config import get_settings
from .domain.entities.recipe_draft import RecipeDraftStatus
from .domain.ports.draft_event_bus import DraftEventBusPort
from .domain.ports.grocery_repository import GroceryRepositoryPort
from .domain.ports.meal_repository import MealRepositoryPort
from .domain.ports.recipe_draft_repository import RecipeDraftRepositoryPort
from .domain.ports.recipe_repository import RecipeRepositoryPort
from .infra.db import AsyncSession, SessionFactory, SessionLocal, get_raw_pg_dsn, get_session
from .infra.draft_event_bus import DraftEventBus
from .infra.models.recipe_draft import RecipeDraft as RecipeDraftModel
from .infra.repositories.grocery_repository import GroceryRepositoryImpl
from .infra.repositories.meal_repository import MealRepositoryImpl
from .infra.repositories.recipe_draft_repository import RecipeDraftRepositoryImpl
from .infra.repositories.recipe_repository import RecipeRepositoryImpl
from .use_cases.grocery_use_cases import GroceryUseCases
from .use_cases.meal_use_cases import MealUseCases
from .use_cases.recipe_draft_use_cases import RecipeDraftUseCases
from .use_cases.recipe_generator import RecipeGenerator
from .use_cases.recipe_use_cases import RecipeUseCases
from .use_cases.stats_use_cases import StatsUseCases

# Global instances for singleton pattern
_recipe_repository: ContextVar[RecipeRepositoryPort | None] = ContextVar("recipe_repository", default=None)
_recipe_use_cases: ContextVar[RecipeUseCases | None] = ContextVar("recipe_use_cases", default=None)
_recipe_draft_repository: ContextVar[RecipeDraftRepositoryPort | None] = ContextVar(
    "recipe_draft_repository", default=None
)
_recipe_draft_use_cases: ContextVar[RecipeDraftUseCases | None] = ContextVar("recipe_draft_use_cases", default=None)
_grocery_repository: ContextVar[GroceryRepositoryPort | None] = ContextVar("grocery_repository", default=None)
_grocery_use_cases: ContextVar[GroceryUseCases | None] = ContextVar("grocery_use_cases", default=None)
_meal_repository: ContextVar[MealRepositoryPort | None] = ContextVar("meal_repository", default=None)
_meal_use_cases: ContextVar[MealUseCases | None] = ContextVar("meal_use_cases", default=None)
_stats_use_cases: ContextVar[StatsUseCases | None] = ContextVar("stats_use_cases", default=None)
_recipe_generator: ContextVar[RecipeGenerator | None] = ContextVar("recipe_generator", default=None)
_llm: ContextVar[BaseChatModel | None] = ContextVar("llm", default=None)
_judge_llm: ContextVar[BaseChatModel | None] = ContextVar("judge_llm", default=None)
_checkpointer: ContextVar[AsyncPostgresSaver | None] = ContextVar("checkpointer", default=None)
_event_bus: ContextVar[DraftEventBusPort | None] = ContextVar("event_bus", default=None)

_shared_event_bus: DraftEventBusPort | None = None
"""Module-level, not a ContextVar or function-local: task contexts differ, so all must share this single bus."""


def get_llm() -> BaseChatModel:
    if _llm.get() is None:
        settings = get_settings()

        if not settings.mistral_api_key:
            raise RuntimeError("LLM init failed. Please provide a Mistral API key.")

        _llm.set(
            ChatMistralAI(
                mistral_api_key=settings.mistral_api_key,
                model=settings.ai_model,
                temperature=settings.ai_temperature,
                max_tokens=2000,
            )
        )

    return _llm.get()  # type: ignore


def get_judge_llm() -> BaseChatModel:
    if _judge_llm.get() is None:
        settings = get_settings()

        if not settings.mistral_api_key:
            raise RuntimeError("LLM init failed. Please provide a Mistral API key.")

        _judge_llm.set(
            ChatMistralAI(
                mistral_api_key=settings.mistral_api_key,
                model=settings.judge_model_resolved,
                temperature=settings.judge_temperature,
                max_tokens=settings.judge_max_tokens,
            )
        )

    return _judge_llm.get()  # type: ignore


def get_session_factory() -> SessionFactory:
    """Dependency for the session factory, used to fan out concurrent read queries."""
    return SessionLocal


def get_event_bus() -> DraftEventBusPort:
    """Dependency for the draft event bus singleton.

    Every context resolves to one process-wide instance: the lifespan starts
    the listener in its own task context, which request handlers do not
    share, so a per-context bus would never be the one listening.
    """
    global _shared_event_bus
    if _event_bus.get() is None:
        if _shared_event_bus is None:
            _shared_event_bus = DraftEventBus(get_raw_pg_dsn())
        _event_bus.set(_shared_event_bus)
    return _event_bus.get()  # type: ignore


def _checkpointer_conn_string() -> str:
    """Derive a psycopg-compatible connection string from settings."""
    return get_settings().database_url.replace("postgresql+asyncpg://", "postgresql://")


async def get_checkpointer() -> AsyncPostgresSaver:
    """Dependency for the checkpointer singleton, running setup() on first use.

    The connection is opened directly instead of via ``from_conn_string``:
    that classmethod is an async context manager that closes the connection
    on exit, which would leave the singleton with a closed connection.
    """
    if _checkpointer.get() is None:
        conn = await AsyncConnection.connect(
            _checkpointer_conn_string(), autocommit=True, prepare_threshold=0, row_factory=dict_row
        )
        saver = AsyncPostgresSaver(conn=conn)
        await saver.setup()
        _checkpointer.set(saver)
    return _checkpointer.get()  # type: ignore


async def close_checkpointer() -> None:
    """Close the current context's checkpointer connection."""
    saver = _checkpointer.get()
    if saver is not None:
        await saver.conn.close()
        _checkpointer.set(None)


async def resume_generating_drafts(active_drafts: set[int]) -> list[asyncio.Task[None]]:
    """On boot, find all status=generating drafts and re-schedule them.

    Returns the created tasks so the lifespan can cancel them on shutdown.
    """
    async with SessionLocal() as session:
        result = await session.execute(select(RecipeDraftModel).where(RecipeDraftModel.status == "generating"))
        drafts = result.scalars().all()

    tasks: list[asyncio.Task[None]] = []
    for draft in drafts:
        if draft.id in active_drafts:
            continue
        active_drafts.add(draft.id)
        task = asyncio.create_task(_resume_draft(draft.id, active_drafts))
        tasks.append(task)
    return tasks


async def _resume_draft(draft_id: int, active_drafts: set[int]) -> None:
    """Resume a single draft from its checkpoint, emitting a resumed event."""
    try:
        async with SessionLocal() as session:
            payload = json.dumps({"draft_id": draft_id, "type": "progress", "step": "resumed"})
            await session.execute(text("SELECT pg_notify('draft_events', :payload)"), {"payload": payload})
            await session.commit()
        await run_generation_background_task(draft_id, resume=True)
    except Exception:
        async with SessionLocal() as session:
            result = await session.execute(select(RecipeDraftModel).where(RecipeDraftModel.id == draft_id))
            draft_model = result.scalar_one_or_none()
            if draft_model is not None and draft_model.status == "generating":
                draft_model.status = "failed"
                draft_model.error_message = "Boot-time resume task failed"
                await session.commit()
    finally:
        active_drafts.discard(draft_id)


def get_recipe_repository(
    session: Annotated[AsyncSession, Depends(get_session)],
    session_factory: Annotated[SessionFactory, Depends(get_session_factory)],
) -> RecipeRepositoryPort:
    """Dependency for RecipeRepository."""
    if _recipe_repository.get() is None:
        _recipe_repository.set(RecipeRepositoryImpl(session, session_factory))
    return _recipe_repository.get()  # type: ignore


def get_recipe_use_cases(
    repository: Annotated[RecipeRepositoryPort, Depends(get_recipe_repository)],
) -> RecipeUseCases:
    """Dependency for RecipeUseCases."""
    if _recipe_use_cases.get() is None:
        _recipe_use_cases.set(RecipeUseCases(repository))
    return _recipe_use_cases.get()  # type: ignore


def get_grocery_repository(
    session: Annotated[AsyncSession, Depends(get_session)],
    session_factory: Annotated[SessionFactory, Depends(get_session_factory)],
) -> GroceryRepositoryPort:
    """Dependency for GroceryRepository."""
    if _grocery_repository.get() is None:
        _grocery_repository.set(GroceryRepositoryImpl(session, session_factory))
    return _grocery_repository.get()  # type: ignore


def get_grocery_use_cases(
    repository: Annotated[GroceryRepositoryPort, Depends(get_grocery_repository)],
) -> GroceryUseCases:
    """Dependency for GroceryUseCases."""
    if _grocery_use_cases.get() is None:
        _grocery_use_cases.set(GroceryUseCases(repository))
    return _grocery_use_cases.get()  # type: ignore


def get_meal_repository(
    session: Annotated[AsyncSession, Depends(get_session)],
) -> MealRepositoryPort:
    """Dependency for MealRepository."""
    if _meal_repository.get() is None:
        _meal_repository.set(MealRepositoryImpl(session))
    return _meal_repository.get()  # type: ignore


def get_meal_use_cases(
    meal_repository: Annotated[MealRepositoryPort, Depends(get_meal_repository)],
    recipe_repository: Annotated[RecipeRepositoryPort, Depends(get_recipe_repository)],
) -> MealUseCases:
    """Dependency for MealUseCases."""
    if _meal_use_cases.get() is None:
        _meal_use_cases.set(MealUseCases(meal_repository, recipe_repository))
    return _meal_use_cases.get()  # type: ignore


def get_recipe_draft_repository(
    session: Annotated[AsyncSession, Depends(get_session)],
    session_factory: Annotated[SessionFactory, Depends(get_session_factory)],
) -> RecipeDraftRepositoryPort:
    """Dependency for RecipeDraftRepository."""
    if _recipe_draft_repository.get() is None:
        _recipe_draft_repository.set(RecipeDraftRepositoryImpl(session, session_factory))
    return _recipe_draft_repository.get()  # type: ignore


async def get_stats_repositories(
    session_factory: Annotated[SessionFactory, Depends(get_session_factory)],
) -> AsyncIterator[tuple[RecipeRepositoryPort, RecipeDraftRepositoryPort, GroceryRepositoryPort]]:
    """One pooled session per repository, so the stats queries can run concurrently.

    A single AsyncSession cannot run concurrent operations on one asyncpg
    connection, so each repository gets its own short-lived session here.
    """
    async with (
        session_factory() as recipe_session,
        session_factory() as draft_session,
        session_factory() as grocery_session,
    ):
        yield (
            RecipeRepositoryImpl(recipe_session, session_factory),
            RecipeDraftRepositoryImpl(draft_session, session_factory),
            GroceryRepositoryImpl(grocery_session, session_factory),
        )


def get_stats_use_cases(
    repositories: Annotated[
        tuple[RecipeRepositoryPort, RecipeDraftRepositoryPort, GroceryRepositoryPort],
        Depends(get_stats_repositories),
    ],
) -> StatsUseCases:
    """Dependency for StatsUseCases."""
    if _stats_use_cases.get() is None:
        recipe_repository, draft_repository, grocery_repository = repositories
        _stats_use_cases.set(
            StatsUseCases(
                recipe_repository=recipe_repository,
                draft_repository=draft_repository,
                grocery_repository=grocery_repository,
            )
        )
    return _stats_use_cases.get()  # type: ignore


def get_recipe_generator(
    meal_repository: Annotated[MealRepositoryPort, Depends(get_meal_repository)],
    recipe_repository: Annotated[RecipeRepositoryPort, Depends(get_recipe_repository)],
) -> RecipeGenerator:
    if _recipe_generator.get() is None:
        _recipe_generator.set(
            RecipeGenerator(
                judge_llm=get_judge_llm(),
                llm=get_llm(),
                meal_repository=meal_repository,
                recipe_repository=recipe_repository,
                max_attempts=3,
            )
        )
    return _recipe_generator.get()  # type: ignore


def get_recipe_draft_use_cases(
    draft_repository: Annotated[RecipeDraftRepositoryPort, Depends(get_recipe_draft_repository)],
    recipe_repository: Annotated[RecipeRepositoryPort, Depends(get_recipe_repository)],
    recipe_generator: Annotated[RecipeGenerator, Depends(get_recipe_generator)],
) -> RecipeDraftUseCases:
    if _recipe_draft_use_cases.get() is None:
        _recipe_draft_use_cases.set(
            RecipeDraftUseCases(
                draft_repository=draft_repository,
                recipe_repository=recipe_repository,
                recipe_generator=recipe_generator,
            )
        )
    return _recipe_draft_use_cases.get()  # type: ignore


def override_recipe_repository(
    impl: RecipeRepositoryPort,
) -> None:
    _recipe_repository.set(impl)


def override_recipe_draft_repository(
    impl: RecipeDraftRepositoryPort,
) -> None:
    _recipe_draft_repository.set(impl)


def override_grocery_repository(
    impl: GroceryRepositoryPort,
) -> None:
    _grocery_repository.set(impl)


def override_meal_repository(
    impl: MealRepositoryPort,
) -> None:
    _meal_repository.set(impl)


def override_llm(
    impl: BaseChatModel,
) -> None:
    _llm.set(impl)


async def run_generation_background_task(draft_id: int, resume: bool = False) -> None:
    """Background task entry point: builds its own dependencies from SessionLocal
    and runs the generation graph for the given draft.

    Must never use the request-scoped session — by the time this runs the
    request has already returned and its session is closed.
    """
    async with SessionLocal() as session:
        draft_repo = RecipeDraftRepositoryImpl(session, SessionLocal)
        recipe_repo = RecipeRepositoryImpl(session, SessionLocal)
        meal_repo = MealRepositoryImpl(session)
        checkpointer = await get_checkpointer()
        generator = RecipeGenerator(
            judge_llm=get_judge_llm(),
            llm=get_llm(),
            meal_repository=meal_repo,
            recipe_repository=recipe_repo,
            max_attempts=3,
            checkpointer=checkpointer,
        )

        async def progress_callback(did: int, step: str) -> None:
            await draft_repo.update_last_step_and_notify(did, step)

        use_cases = RecipeDraftUseCases(
            draft_repository=draft_repo,
            recipe_repository=recipe_repo,
            recipe_generator=generator,
            progress_callback=progress_callback,
        )
        await use_cases.run_generation(draft_id, resume=resume)

        final_draft = await draft_repo.get_by_id(draft_id)
        if final_draft is not None and final_draft.status in (RecipeDraftStatus.DRAFT, RecipeDraftStatus.FAILED):
            event_type = "done" if final_draft.status == RecipeDraftStatus.DRAFT else "failed"
            payload = json.dumps(
                {
                    "draft_id": draft_id,
                    "type": event_type,
                    "status": final_draft.status.value,
                }
            )
            await session.execute(text("SELECT pg_notify('draft_events', :payload)"), {"payload": payload})
            await session.commit()
            try:
                await checkpointer.adelete_thread(f"draft-{draft_id}")
            except Exception:
                pass
