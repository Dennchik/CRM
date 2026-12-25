import os
import subprocess
import sys
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.engine import make_url

BACKEND_DIR = Path(__file__).resolve().parents[1]


def _resolve_test_database_url() -> str:
    override = os.environ.get("CRYSTAL_TEST_DATABASE_URL")
    if override:
        return override

    from app.core.config import get_settings

    base = get_settings().database_url
    if not base:
        raise RuntimeError("Для тестов задайте CRYSTAL_DATABASE_URL или CRYSTAL_TEST_DATABASE_URL.")
    # str(URL) скрывает пароль; для подключения нужен полный URL.
    return make_url(base).set(database="crystal_crm_test").render_as_string(hide_password=False)


TEST_DATABASE_URL = _resolve_test_database_url()
os.environ["CRYSTAL_DATABASE_URL"] = TEST_DATABASE_URL
os.environ["CRYSTAL_ENVIRONMENT"] = "test"
os.environ.setdefault("CRYSTAL_SECRET_KEY", "test-secret-key-0123456789abcdef")

from app.core.config import get_settings  # noqa: E402

get_settings.cache_clear()

from app.core.database import dispose_database, get_engine  # noqa: E402
from app.core.rate_limit import reset_rate_limits  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _apply_migrations() -> None:
    env = {**os.environ, "CRYSTAL_DATABASE_URL": TEST_DATABASE_URL}
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND_DIR,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    reset_rate_limits()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac

    async with get_engine().begin() as connection:
        await connection.execute(
            text(
                "TRUNCATE organizations, users, memberships, audit_log, auth_sessions, "
                "companies, contacts, contact_company_links, leads, deals, "
                "deal_transitions, deal_participants, tasks, task_tags, tags, projects, "
                "task_templates, task_participants, activities, comments, "
                "pipeline_stages, pipelines CASCADE"
            )
        )
    await dispose_database()
    reset_rate_limits()
