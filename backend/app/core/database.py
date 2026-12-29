from collections.abc import AsyncIterator
from functools import lru_cache

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import get_settings


@lru_cache
def get_engine() -> AsyncEngine:
    database_url = get_settings().database_url
    if not database_url:
        raise RuntimeError("Не задана переменная CRYSTAL_DATABASE_URL.")

    return create_async_engine(
        database_url,
        echo=get_settings().sql_echo,
        pool_pre_ping=True,
    )


@lru_cache
def get_session_factory() -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(get_engine(), expire_on_commit=False)


async def get_db_session() -> AsyncIterator[AsyncSession]:
    """Legacy shared-database dependency; retained until API migration is complete."""
    async with get_session_factory()() as session:
        yield session


@lru_cache
def get_core_engine() -> AsyncEngine:
    settings = get_settings()
    database_url = settings.core_database_url or settings.database_url
    if not database_url:
        raise RuntimeError(
            "Не задана переменная CRYSTAL_CORE_DATABASE_URL "
            "(или CRYSTAL_DATABASE_URL для legacy-режима)."
        )

    return create_async_engine(
        database_url,
        echo=settings.sql_echo,
        pool_size=5,
        max_overflow=5,
        pool_pre_ping=True,
    )


@lru_cache
def get_core_session_factory() -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(get_core_engine(), expire_on_commit=False)


async def get_core_db_session() -> AsyncIterator[AsyncSession]:
    """Platform Core session. In legacy mode it temporarily targets the shared DB."""
    async with get_core_session_factory()() as session:
        yield session


async def check_database_connection() -> None:
    async with get_engine().connect() as connection:
        await connection.execute(text("SELECT 1"))


async def check_core_database_connection() -> None:
    core_tables = (
        "organizations",
        "users",
        "auth_sessions",
        "memberships",
        "database_clusters",
        "tenant_database_placements",
        "platform_audit_log",
        "core_outbox_events",
        "core_inbox_messages",
        "core_event_attempts",
        "tenant_legal_holds",
        "tenant_deletion_approvals",
        "tenant_database_operations",
    )
    async with get_core_engine().connect() as connection:
        for table_name in core_tables:
            await connection.execute(text(f"SELECT 1 FROM {table_name} LIMIT 1"))


async def dispose_database() -> None:
    if get_engine.cache_info().currsize:
        await get_engine().dispose()

    get_session_factory.cache_clear()
    get_engine.cache_clear()


async def dispose_core_database() -> None:
    if get_core_engine.cache_info().currsize:
        await get_core_engine().dispose()

    get_core_session_factory.cache_clear()
    get_core_engine.cache_clear()
