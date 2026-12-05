import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from .config import get_settings
from .controllers.rest.exceptions import register_exception_handlers
from .controllers.rest.grocery_routes import router as groceries_router
from .controllers.rest.meal_routes import router as meals_router
from .controllers.rest.middlewares import add_middleware
from .controllers.rest.recipe_draft_routes import router as recipe_drafts_router
from .controllers.rest.recipe_routes import router as recipes_router
from .controllers.rest.stats_routes import router as stats_router
from .di import get_event_bus, resume_generating_drafts
from .infra.checkpointer import close_checkpointer, init_checkpointer
from .infra.db import close_db

settings = get_settings()

_active_drafts: set[int] = set()
_resume_tasks: list[asyncio.Task[None]] = []


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    await init_checkpointer()
    bus = get_event_bus()
    await bus.start()
    _resume_tasks.extend(await resume_generating_drafts(_active_drafts))
    yield
    for task in _resume_tasks:
        task.cancel()
    await bus.stop()
    await close_checkpointer()
    await close_db()


def create_app() -> FastAPI:
    app = FastAPI(title=settings.app_name, lifespan=lifespan)
    add_middleware(app)
    register_exception_handlers(app)
    app.include_router(recipes_router, prefix="/api/v1", tags=["recipes"])
    app.include_router(recipe_drafts_router, prefix="/api/v1", tags=["recipe-drafts"])
    app.include_router(groceries_router, prefix="/api/v1", tags=["groceries"])
    app.include_router(meals_router, prefix="/api/v1", tags=["meals"])
    app.include_router(stats_router, prefix="/api/v1", tags=["stats"])

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
