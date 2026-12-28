"""Platform Core database engine and session factory."""

from collections.abc import AsyncIterator
from functools import lru_cache

from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import get_settings


@lru_cache
def get_core_engine() -> AsyncEngine:
    database_url = get_settings().core_database_url
    if not database_url:
        raise RuntimeError("Не задана переменная CRYSTAL_CORE_DATABASE_URL.")
    if make_url(database_url).drivername != "postgresql+asyncpg":
        raise RuntimeError("Platform Core DB требует драйвер postgresql+asyncpg.")

    return create_async_engine(
        database_url,
        echo=get_settings().sql_echo,
        pool_size=5,
        max_overflow=5,
        pool_pre_ping=True,
    )


@lru_cache
def get_core_session_factory() -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(get_core_engine(), expire_on_commit=False)


async def get_core_db_session() -> AsyncIterator[AsyncSession]:
    async with get_core_session_factory()() as session:
        yield session


async def check_core_database_connection() -> None:
    async with get_core_engine().connect() as connection:
        await connection.execute(text("SELECT 1"))


async def dispose_core_database() -> None:
    if get_core_engine.cache_info().currsize:
        await get_core_engine().dispose()
    get_core_session_factory.cache_clear()
    get_core_engine.cache_clear()
