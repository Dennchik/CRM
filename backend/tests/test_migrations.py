import os
import subprocess
import sys

from tests.conftest import BACKEND_DIR, TEST_DATABASE_URL


def _alembic(*args: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "CRYSTAL_DATABASE_URL": TEST_DATABASE_URL}
    return subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=BACKEND_DIR,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )


def test_migrations_downgrade_and_upgrade_roundtrip() -> None:
    _alembic("downgrade", "base")
    _alembic("upgrade", "head")

    current = _alembic("current")
    assert "0014_rename_deal_outcomes (head)" in current.stdout
