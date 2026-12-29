import asyncio
import os
import subprocess
import sys
import tempfile
import time
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.engine import make_url

BACKEND_DIR = Path(__file__).resolve().parents[1]


def _validate_test_database_url(database_url: str) -> str:
    """Fail-closed проверка адреса до миграций и очистки тестовой БД."""
    parsed_url = make_url(database_url)

    if parsed_url.drivername != "postgresql+asyncpg":
        raise RuntimeError("Тесты разрешены только с PostgreSQL через драйвер postgresql+asyncpg.")

    if parsed_url.database != "crystal_crm_test":
        raise RuntimeError(
            "Тесты остановлены: CRYSTAL_TEST_DATABASE_URL должен указывать "
            "строго на базу crystal_crm_test."
        )

    if parsed_url.host not in {"localhost", "127.0.0.1", "::1"}:
        raise RuntimeError("Тесты остановлены: тестовая БД должна находиться на локальном хосте.")

    return parsed_url.render_as_string(hide_password=False)


def _resolve_test_database_url() -> str:
    from app.core.config import get_settings

    settings = get_settings()
    if settings.environment not in {"local", "test"}:
        raise RuntimeError(
            "Запуск тестов запрещён: CRYSTAL_ENVIRONMENT должен быть local или test."
        )

    override = os.environ.get("CRYSTAL_TEST_DATABASE_URL")
    if override:
        return _validate_test_database_url(override)

    base = settings.database_url
    if not base:
        raise RuntimeError("Для тестов задайте CRYSTAL_DATABASE_URL или CRYSTAL_TEST_DATABASE_URL.")

    # Безопасный fallback: имя базы заменяется, исходный URL не используется для записи.
    # str(URL) скрывает пароль; для подключения нужен полный URL.
    test_url = make_url(base).set(database="crystal_crm_test")
    return _validate_test_database_url(test_url.render_as_string(hide_password=False))


TEST_DATABASE_URL = _resolve_test_database_url()
os.environ["CRYSTAL_DATABASE_URL"] = TEST_DATABASE_URL
# Пустое значение перекрывает Core URL из .env: тесты не должны попасть в рабочий Core.
os.environ["CRYSTAL_CORE_DATABASE_URL"] = ""
os.environ["CRYSTAL_ENVIRONMENT"] = "test"
os.environ.setdefault("CRYSTAL_SECRET_KEY", "test-secret-key-0123456789abcdef")

from app.core.config import get_settings  # noqa: E402

get_settings.cache_clear()

from app.core.database import dispose_core_database, dispose_database, get_engine  # noqa: E402
from app.core.rate_limit import reset_rate_limits  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _test_database_lock() -> Iterator[None]:
    """Не допускает одновременную работу нескольких Pytest-процессов с одной БД."""
    lock_path = Path(tempfile.gettempdir()) / "crystal_crm_test_database.lock"
    lock_file = lock_path.open("a+b")

    lock_file.seek(0, os.SEEK_END)
    if lock_file.tell() == 0:
        lock_file.write(b"0")
        lock_file.flush()
    lock_file.seek(0)

    deadline = time.monotonic() + 300
    locked = False

    try:
        if os.name == "nt":
            import msvcrt

            while time.monotonic() < deadline:
                try:
                    lock_file.seek(0)
                    msvcrt.locking(lock_file.fileno(), msvcrt.LK_NBLCK, 1)
                    locked = True
                    break
                except OSError:
                    time.sleep(0.25)
        else:
            import fcntl

            fcntl_module: Any = fcntl
            while time.monotonic() < deadline:
                try:
                    fcntl_module.flock(
                        lock_file.fileno(), fcntl_module.LOCK_EX | fcntl_module.LOCK_NB
                    )
                    locked = True
                    break
                except BlockingIOError:
                    time.sleep(0.25)

        if not locked:
            raise TimeoutError(
                "Не удалось получить блокировку crystal_crm_test за 300 секунд. "
                "Возможно, другой процесс Pytest ещё использует тестовую БД."
            )

        yield
    finally:
        if locked:
            lock_file.seek(0)
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(lock_file.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl_release: Any = fcntl
                fcntl_release.flock(lock_file.fileno(), fcntl_release.LOCK_UN)
        lock_file.close()


@pytest.fixture(scope="session", autouse=True)
def _apply_migrations(_test_database_lock: None) -> None:
    env = {**os.environ, "CRYSTAL_DATABASE_URL": TEST_DATABASE_URL}
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND_DIR,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )
    # Legacy-набор использует общую тестовую БД. Добавляем снимок новой WMS-схемы
    # только сюда, не переписывая историческую production-цепочку 0034.
    from alembic.config import Config
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from alembic.script import ScriptDirectory
    from sqlalchemy import inspect
    from sqlalchemy.engine import Connection
    from sqlalchemy.ext.asyncio import create_async_engine

    configuration = Config(str(BACKEND_DIR / "alembic-tenant.ini"))
    configuration.set_main_option("script_location", str(BACKEND_DIR / "migrations_tenant"))
    revision = ScriptDirectory.from_config(configuration).get_revision("warehouse_0002")
    assert revision is not None
    core_configuration = Config(str(BACKEND_DIR / "alembic-core.ini"))
    core_configuration.set_main_option("script_location", str(BACKEND_DIR / "migrations_core"))
    core_revision = ScriptDirectory.from_config(core_configuration).get_revision("core_0002")
    assert core_revision is not None

    def prepare(connection: Connection) -> None:
        if not inspect(connection).has_table("warehouse_units"):
            with Operations.context(MigrationContext.configure(connection)):
                revision.module.upgrade()
        # Core-only обработчики проверяются без доступа к действующей Core DB.
        # Legacy identity-таблицы здесь уже существуют; добавляем недостающие
        # registry/audit таблицы и применяем настоящий снимок core_0002.
        from app.db.metadata import CORE_METADATA

        CORE_METADATA.create_all(
            connection,
            tables=[
                CORE_METADATA.tables[name] for name in (
                    "database_clusters", "tenant_database_placements",
                    "tenant_database_operations", "platform_audit_log",
                )
            ],
        )
        if not inspect(connection).has_table("core_outbox_events"):
            with Operations.context(MigrationContext.configure(connection)):
                core_revision.module.upgrade()

    async def prepare_schema() -> None:
        engine = create_async_engine(_validate_test_database_url(TEST_DATABASE_URL))
        try:
            async with engine.begin() as connection:
                await connection.run_sync(prepare)
        finally:
            await engine.dispose()

    asyncio.run(prepare_schema())


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    reset_rate_limits()
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            yield ac
    finally:
        try:
            async with get_engine().begin() as connection:
                await connection.execute(
                    text(
                        "TRUNCATE organizations, users, memberships, audit_log, auth_sessions, "
                        "inbox_messages, event_delivery_attempts, event_deliveries, outbox_events, "
                        "companies, contacts, contact_company_links, leads, deals, "
                        "deal_transitions, deal_participants, tasks, task_tags, tags, projects, "
                        "task_templates, task_participants, activities, comments, "
                        "pipeline_stages, pipelines, warehouses, warehouse_products, "
                        "warehouse_units, warehouse_documents, warehouse_document_lines, "
                        "warehouse_stock_movements, warehouse_stock_balances, "
                        "warehouse_reservations, "
                        "warehouse_reservation_entries, warehouse_command_results, "
                        "warehouse_document_history, core_event_attempts, core_inbox_messages, "
                        "core_outbox_events, tenant_database_operations, "
                        "tenant_database_placements, "
                        "database_clusters, platform_audit_log CASCADE"
                    )
                )
        finally:
            await dispose_core_database()
            await dispose_database()
            reset_rate_limits()
