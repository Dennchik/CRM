"""Только чтение: готовность локальной центральной базы к представлениям."""

import argparse
import asyncio
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import text

from app.core.config import get_settings
from app.core.database import get_core_engine


async def prepare(output: Path) -> None:
    if not get_settings().core_database_url:
        raise ValueError("Требуется отдельное подключение центральной базы.")
    engine = get_core_engine()
    url = engine.url
    if (
        url.host not in {"localhost", "127.0.0.1"}
        or url.port != 5434
        or url.database != "crystal_platform_core"
    ):
        raise ValueError("Разрешена только согласованная локальная центральная база.")
    source = Path("migrations_core/versions/0008_saved_list_views.py")
    try:
        async with engine.connect() as connection:
            await connection.execute(text("SET TRANSACTION READ ONLY"))
            database = await connection.scalar(text("SELECT current_database()"))
            revisions = list(
                await connection.scalars(text("SELECT version_num FROM alembic_version_core"))
            )
            exists = bool(
                await connection.scalar(
                    text("SELECT to_regclass('public.saved_list_views') IS NOT NULL")
                )
            )
            can_create = bool(
                await connection.scalar(
                    text("SELECT has_schema_privilege(current_user, 'public', 'CREATE')")
                )
            )
            can_update_revision = bool(
                await connection.scalar(
                    text(
                        "SELECT has_table_privilege(current_user, 'alembic_version_core', 'UPDATE')"
                    )
                )
            )
            qa_roles: dict[str, int] = dict(
                (
                    await connection.execute(
                        text("""
                SELECT m.role_code, count(*) FROM memberships m
                JOIN users u ON u.id = m.user_id
                JOIN organizations o ON o.id = m.tenant_id
                WHERE o.id = 'f43d31eb-9ff4-4afa-84bc-d797bdfba551'
                  AND o.slug = 'wms-p14-5645c742eb'
                  AND m.is_active AND u.is_active
                  AND m.role_code IN ('owner', 'admin')
                GROUP BY m.role_code
            """)
                    )
                ).all()
            )
            actors_ready = all(qa_roles.get(role, 0) > 0 for role in ("owner", "admin"))
            result = {
                "prepared_at": datetime.now(UTC).isoformat(),
                "database": database,
                "host": url.host,
                "port": url.port,
                "current_revisions": revisions,
                "target_revision": "core_0008",
                "source_file": str(source).replace("\\", "/"),
                "source_checksum": hashlib.sha256(source.read_bytes()).hexdigest(),
                "table_already_exists": exists,
                "can_create": can_create,
                "can_update_revision": can_update_revision,
                "ready": actors_ready
                and revisions == ["core_0007"]
                and not exists
                and can_create
                and can_update_revision,
                "applied": False,
                "tenant_databases_affected": 0,
                "qa_tenant_id": "f43d31eb-9ff4-4afa-84bc-d797bdfba551",
                "acceptance_accounts": "existing_active_owner_and_admin_only",
                "acceptance_accounts_ready": actors_ready,
            }
        output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"Готовность центральной базы: {result['ready']}; миграция не применялась.")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    asyncio.run(prepare(parser.parse_args().output))
