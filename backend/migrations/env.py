import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.ext.asyncio import async_engine_from_config

from app.core.config import get_settings
from app.db.base import Base
from app.modules.activities import models as activities_models  # noqa: F401
from app.modules.audit import models as audit_models  # noqa: F401
from app.modules.companies import models as companies_models  # noqa: F401
from app.modules.contacts import models as contacts_models  # noqa: F401
from app.modules.deals import models as deals_models  # noqa: F401
from app.modules.events import models as events_models  # noqa: F401
from app.modules.identity_access import models  # noqa: F401
from app.modules.leads import models as leads_models  # noqa: F401
from app.modules.product_registry import models as product_registry_models  # noqa: F401
from app.modules.relationships import models as relationships_models  # noqa: F401
from app.modules.tasks import models as tasks_models  # noqa: F401
from app.modules.warehouse import models as warehouse_models  # noqa: F401

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def get_database_url() -> str:
    database_url = get_settings().database_url
    if not database_url:
        raise RuntimeError("Для миграций задайте переменную CRYSTAL_DATABASE_URL.")

    return database_url


def run_migrations_offline() -> None:
    context.configure(
        url=get_database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
        compare_server_default=True,
    )

    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    configuration = config.get_section(config.config_ini_section) or {}
    configuration["sqlalchemy.url"] = get_database_url()
    connectable = async_engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_async_migrations())
