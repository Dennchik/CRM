"""Согласованное применение только core_0008 к локальной центральной базе."""

import argparse
import asyncio
import hashlib
import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import text

from app.core.config import get_settings
from app.core.database import get_core_engine


async def apply(plan_path: Path, output: Path, approved: bool) -> None:
    if not approved:
        raise ValueError("Требуется отдельное разрешение пользователя и --approved.")
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    source = Path("migrations_core/versions/0008_saved_list_views.py")
    if (
        not plan["ready"]
        or plan["target_revision"] != "core_0008"
        or plan["source_checksum"] != hashlib.sha256(source.read_bytes()).hexdigest()
    ):
        raise ValueError("План или файл миграции изменился.")
    database_url = get_settings().core_database_url
    if not database_url:
        raise ValueError("Отдельная центральная база не настроена.")
    engine = get_core_engine()
    url = engine.url
    if (
        url.host not in {"localhost", "127.0.0.1"}
        or url.port != 5434
        or url.database != "crystal_platform_core"
        or plan["database"] != url.database
    ):
        raise ValueError("Разрешена только согласованная локальная центральная база.")
    result: dict[str, Any] = {
        "started_at": datetime.now(UTC).isoformat(),
        "database": url.database,
        "revision": "core_0008",
        "source_checksum": plan["source_checksum"],
        "passed": False,
        "tenant_databases_affected": 0,
    }
    try:
        async with engine.connect() as connection:
            await connection.execute(text("SET TRANSACTION READ ONLY"))
            revisions = list(
                await connection.scalars(text("SELECT version_num FROM alembic_version_core"))
            )
            exists = await connection.scalar(
                text("SELECT to_regclass('public.saved_list_views') IS NOT NULL")
            )
            if revisions != ["core_0007"] or exists:
                raise ValueError("Состояние центральной базы изменилось после подготовки плана.")
        environment = dict(os.environ)
        environment["CRYSTAL_CORE_DATABASE_URL"] = database_url
        completed = await asyncio.to_thread(
            subprocess.run,
            [sys.executable, "-m", "alembic", "-c", "alembic-core.ini", "upgrade", "core_0008"],
            env=environment,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            check=False,
        )
        result["command_exit_code"] = completed.returncode
        if completed.returncode:
            # Не включаем вывод процесса: исключение подключения может содержать реквизиты.
            raise RuntimeError("Миграция не завершилась; требуется локальная диагностика.")
        async with engine.connect() as connection:
            await connection.execute(text("SET TRANSACTION READ ONLY"))
            result["current_revisions"] = list(
                await connection.scalars(text("SELECT version_num FROM alembic_version_core"))
            )
            result["table_exists"] = bool(
                await connection.scalar(
                    text("SELECT to_regclass('public.saved_list_views') IS NOT NULL")
                )
            )
            result["passed"] = (
                result["current_revisions"] == ["core_0008"] and result["table_exists"]
            )
            if not result["passed"]:
                raise RuntimeError("Проверка результата миграции не пройдена.")
    finally:
        result["completed_at"] = datetime.now(UTC).isoformat()
        output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        await engine.dispose()
    print("Миграция core_0008 центральной базы применена и проверена.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--approved", action="store_true")
    args = parser.parse_args()
    asyncio.run(apply(args.plan, args.output, args.approved))
