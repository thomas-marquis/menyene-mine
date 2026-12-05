from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncSession as AsyncSession
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from ..config import get_settings

settings = get_settings()

engine = create_async_engine(settings.database_url, echo=settings.debug)
SessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

SessionFactory = async_sessionmaker[AsyncSession]
"""Factory for short-lived sessions, used to fan out concurrent read queries.

A single AsyncSession cannot run concurrent operations on one asyncpg
connection, so concurrent queries each get their own session from the pool.
"""


async def get_session() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        yield session


async def close_db() -> None:
    await engine.dispose()


def get_raw_pg_dsn() -> str:
    """Derive a raw asyncpg DSN from the SQLAlchemy database URL.

    Converts ``postgresql+asyncpg://user:pass@host:port/db`` to
    ``postgresql://user:pass@host:port/db`` for use with asyncpg.connect().
    """
    url = settings.database_url
    return url.replace("postgresql+asyncpg://", "postgresql://")
