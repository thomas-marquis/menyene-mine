"""AsyncPostgresSaver checkpointer for LangGraph graph state persistence.

Checkpointer tables live in a separate ``checkpoints`` schema managed by
``AsyncPostgresSaver.setup()``, outside Alembic (constraint C4).
"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from ..config import get_settings

logger = logging.getLogger(__name__)


def _conn_string() -> str:
    """Derive a psycopg-compatible connection string from settings."""
    url = get_settings().database_url
    return url.replace("postgresql+asyncpg://", "postgresql://")


@asynccontextmanager
async def get_checkpointer() -> AsyncIterator[AsyncPostgresSaver]:
    """Yield an AsyncPostgresSaver, running setup() on first use."""
    async with AsyncPostgresSaver.from_conn_string(_conn_string()) as saver:
        await saver.setup()
        yield saver


_checkpointer: AsyncPostgresSaver | None = None


async def init_checkpointer() -> AsyncPostgresSaver:
    """Initialize and return the singleton checkpointer, running setup()."""
    global _checkpointer
    if _checkpointer is None:
        async with AsyncPostgresSaver.from_conn_string(_conn_string()) as saver:
            await saver.setup()
            _checkpointer = saver
    return _checkpointer


async def close_checkpointer() -> None:
    """Close the singleton checkpointer's underlying pool."""
    global _checkpointer
    if _checkpointer is not None:
        await _checkpointer.conn.close()
        _checkpointer = None
