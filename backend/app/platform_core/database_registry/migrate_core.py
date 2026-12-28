"""Явный запуск миграций настроенной Core DB без fallback на legacy URL."""

import os
import subprocess
import sys
from pathlib import Path

from app.core.config import get_settings


def main() -> int:
    url = get_settings().core_database_url
    if not url:
        raise RuntimeError("Для миграции Core задайте CRYSTAL_CORE_DATABASE_URL.")
    return subprocess.call(
        [sys.executable, "-m", "alembic", "-c", "alembic-core.ini", "upgrade", "head"],
        cwd=Path(__file__).resolve().parents[3],
        env={**os.environ, "CRYSTAL_CORE_DATABASE_URL": url},
    )


if __name__ == "__main__":
    raise SystemExit(main())
