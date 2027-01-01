"""Локальная копия и проверка восстановления только приёмочной базы на Windows.

Без --apply создаёт несекретный план после проверок только для чтения.
Применение требует существующего плана и точного имени новой базы.
Существующие базы не очищает, не удаляет и не перерегистрирует.
"""

import argparse
import asyncio
import hashlib
import json
import os
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select, text
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import AsyncConnection, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.core.database import dispose_core_database, get_core_session_factory
from app.platform_core.database_registry.models import DatabaseCluster, TenantDatabasePlacement
from app.platform_core.database_registry.ports import DatabaseCredentials
from app.platform_core.database_registry.runtime import create_secret_provider
from app.platform_core.identity.models import Organization
from deploy.warehouse_p14_preflight import require_isolated_target, require_local_core

TENANT = UUID("f43d31eb-9ff4-4afa-84bc-d797bdfba551")
BACKEND = Path(__file__).resolve().parents[2]
TOOLS = Path("D:/Program Files/PostgreSQL/18/bin")
ARTIFACT_ROOT = BACKEND / "storage/tdm-acceptance/p4"
DEFAULT_PLAN = BACKEND.parent / "Instructions/P4 — План локального восстановления.json"
MAX_ROWS = 250_000


class AcceptanceError(RuntimeError):
    pass


class RestorePlan(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    run_id: UUID
    tenant_id: UUID
    placement_id: UUID
    placement_version: int
    credential_version: int
    cluster_id: UUID
    host: str
    port: int
    source_database: str
    source_instance_id: UUID
    target_database: str


def validate_plan(plan: RestorePlan) -> None:
    if plan.tenant_id != TENANT or plan.host not in {"localhost", "127.0.0.1"} or plan.port != 5434:
        raise AcceptanceError("isolated_local_target_required")
    expected = "p4_restore_" + plan.run_id.hex[:20]
    if plan.target_database != expected or plan.target_database == plan.source_database:
        raise AcceptanceError("new_restore_database_required")
    if plan.placement_version < 1 or plan.credential_version < 1:
        raise AcceptanceError("invalid_registry_version")


def reviewed_plan(plan_file: Path, confirmed_target: str | None) -> RestorePlan:
    if not plan_file.is_file():
        raise AcceptanceError("existing_plan_required")
    plan = RestorePlan.model_validate_json(plan_file.read_text(encoding="utf-8"))
    validate_plan(plan)
    if confirmed_target != plan.target_database:
        raise AcceptanceError("explicit_target_confirmation_required")
    return plan


def child_environment(
    plan: RestorePlan, credentials: DatabaseCredentials, database: str, ssl_mode: str
) -> dict[str, str]:
    result = {
        key: value
        for key in ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP")
        if (value := os.environ.get(key))
    }
    result.update(
        PGHOST=plan.host,
        PGPORT=str(plan.port),
        PGUSER=credentials.username,
        PGPASSWORD=credentials.password,
        PGDATABASE=database,
        PGSSLMODE=ssl_mode,
        PGCONNECT_TIMEOUT="10",
        PGAPPNAME="crystal-p4-restore-acceptance",
    )
    return result


async def run_tool(
    name: str, arguments: list[str], *, environment: dict[str, str] | None = None
) -> str:
    if name not in {"pg_dump", "pg_restore"}:
        raise AcceptanceError("unexpected_postgresql_tool")
    executable = TOOLS / (name + ".exe")
    if not executable.is_file():
        raise AcceptanceError("postgresql18_tool_missing")
    process = await asyncio.create_subprocess_exec(
        str(executable),
        *arguments,
        env=environment,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        output, _ = await asyncio.wait_for(process.communicate(), timeout=300)
    except (TimeoutError, asyncio.CancelledError):
        if process.returncode is None:
            process.kill()
            await process.wait()
        raise
    if process.returncode != 0:
        raise AcceptanceError(name + "_failed")
    return output.decode("utf-8", errors="replace").strip()


async def tool_versions() -> dict[str, str]:
    versions = {}
    for name in ("pg_dump", "pg_restore"):
        version = await run_tool(name, ["--version"])
        if not re.search(r"\(PostgreSQL\) 18\.", version):
            raise AcceptanceError("postgresql18_required")
        versions[name] = version
    return versions


async def fingerprints(connection: AsyncConnection) -> dict[str, dict[str, Any]]:
    await connection.execute(text("SET TIME ZONE 'UTC'"))
    await connection.execute(text("SET extra_float_digits = 3"))
    tables = list(
        await connection.scalars(
            text(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema='public' AND table_type='BASE TABLE' ORDER BY table_name"
            )
        )
    )
    if not tables or len(tables) > 200:
        raise AcceptanceError("unexpected_table_count")
    result = {}
    total = 0
    preparer = connection.dialect.identifier_preparer
    for table in tables:
        qualified = "public." + preparer.quote(table)
        count = int(await connection.scalar(text(f"SELECT count(*) FROM {qualified}")) or 0)
        total += count
        if total > MAX_ROWS:
            raise AcceptanceError("acceptance_row_limit_exceeded")
        digest = hashlib.sha256()
        query = text(
            f'SELECT to_jsonb(t)::text FROM {qualified} AS t ORDER BY to_jsonb(t)::text COLLATE "C"'
        )
        async with connection.stream(query) as rows:
            async for row in rows:
                digest.update(row[0].encode("utf-8"))
                digest.update(b"\n")
        result[table] = {"rows": count, "sha256": digest.hexdigest()}
    return result


async def execute(plan_file: Path, *, apply: bool, confirmed_target: str | None) -> dict[str, Any]:
    if os.name != "nt":
        raise AcceptanceError("windows_required")
    approved_plan = reviewed_plan(plan_file, confirmed_target) if apply else None
    settings = get_settings()
    require_local_core(settings.environment, settings.core_database_url)
    async with get_core_session_factory()() as core:
        await core.execute(text("SET TRANSACTION READ ONLY"))
        row = (
            await core.execute(
                select(Organization, TenantDatabasePlacement, DatabaseCluster)
                .join(TenantDatabasePlacement, TenantDatabasePlacement.tenant_id == Organization.id)
                .join(DatabaseCluster, DatabaseCluster.id == TenantDatabasePlacement.cluster_id)
                .where(
                    Organization.id == TENANT,
                    Organization.is_active.is_(True),
                    DatabaseCluster.is_active.is_(True),
                )
            )
        ).one()
        organization, placement, cluster = row
        require_isolated_target(organization.slug, cluster.host, cluster.port, placement.status)
        values: dict[str, Any] = dict(
            tenant_id=TENANT,
            placement_id=placement.id,
            placement_version=placement.placement_version,
            credential_version=placement.credential_version,
            cluster_id=cluster.id,
            host=cluster.host,
            port=cluster.port,
            source_database=placement.database_name,
        )
        ssl_mode = cluster.ssl_mode
        migration_ref, admin_ref = placement.migration_secret_ref, cluster.provisioning_secret_ref
    provider = create_secret_provider(settings)
    migration = await provider.resolve(migration_ref)
    administrator = await provider.resolve(admin_ref)

    def database_url(credentials: DatabaseCredentials, database: str) -> URL:
        return URL.create(
            "postgresql+asyncpg",
            username=credentials.username,
            password=credentials.password,
            host=values["host"],
            port=values["port"],
            database=database,
            query={"ssl": ssl_mode},
        )

    source = create_async_engine(
        database_url(migration, values["source_database"]),
        poolclass=NullPool,
        isolation_level="REPEATABLE READ",
        connect_args={"timeout": 10, "command_timeout": 60},
    )
    admin = create_async_engine(
        database_url(administrator, "postgres"),
        poolclass=NullPool,
        isolation_level="AUTOCOMMIT",
        connect_args={"timeout": 10, "command_timeout": 30},
    )
    try:
        async with source.connect() as connection:
            await connection.execute(text("SET TRANSACTION READ ONLY"))
            identity = (
                await connection.execute(
                    text(
                        "SELECT tenant_id, placement_id, database_instance_id "
                        "FROM tenant_database_identity WHERE singleton_id=1"
                    )
                )
            ).one()
            if identity.tenant_id != TENANT or identity.placement_id != values["placement_id"]:
                raise AcceptanceError("source_identity_mismatch")
            values["source_instance_id"] = identity.database_instance_id
            server = int(await connection.scalar(text("SHOW server_version_num")))
            if server // 10000 != 18:
                raise AcceptanceError("source_server18_required")
            versions = await tool_versions()
            if approved_plan is not None or plan_file.exists():
                plan = approved_plan or RestorePlan.model_validate_json(
                    plan_file.read_text(encoding="utf-8")
                )
                if any(getattr(plan, key) != value for key, value in values.items()):
                    raise AcceptanceError("source_changed_since_plan")
            elif apply:
                raise AcceptanceError("existing_plan_required")
            else:
                run_id = uuid4()
                plan = RestorePlan(
                    **values, run_id=run_id, target_database="p4_restore_" + run_id.hex[:20]
                )
            validate_plan(plan)
            if apply and confirmed_target != plan.target_database:
                raise AcceptanceError("explicit_target_confirmation_required")
            async with admin.connect() as management:
                if not await management.scalar(
                    text("SELECT rolsuper OR rolcreatedb FROM pg_roles WHERE rolname=current_user")
                ):
                    raise AcceptanceError("database_creation_permission_missing")
                if await management.scalar(
                    text("SELECT 1 FROM pg_database WHERE datname=:name"),
                    {"name": plan.target_database},
                ):
                    raise AcceptanceError("target_already_exists_no_changes")
            if not apply:
                preview = await fingerprints(connection)
                if not plan_file.exists():
                    with plan_file.open("x", encoding="utf-8") as target:
                        target.write(plan.model_dump_json(indent=2))
                return {
                    "mode": "plan",
                    "source_database": plan.source_database,
                    "target_database": plan.target_database,
                    "plan_file": str(plan_file),
                    "tools": versions,
                    "source_ready": True,
                    "target_absent": True,
                    "source_tables": len(preview),
                    "source_rows": sum(table["rows"] for table in preview.values()),
                    "database_writes": False,
                }

            directory = ARTIFACT_ROOT / plan.run_id.hex
            directory.mkdir(parents=True, exist_ok=False)
            dump = directory / "tenant.dump"
            snapshot = await connection.scalar(text("SELECT pg_export_snapshot()"))
            original = await fingerprints(connection)
            await run_tool(
                "pg_dump",
                [
                    "--format=custom",
                    "--no-owner",
                    "--no-acl",
                    "--no-password",
                    "--snapshot",
                    str(snapshot),
                    "--file",
                    str(dump),
                    "--dbname",
                    plan.source_database,
                ],
                environment=child_environment(plan, migration, plan.source_database, ssl_mode),
            )
        async with admin.connect() as management:
            preparer = management.dialect.identifier_preparer
            target_name = preparer.quote(plan.target_database)
            owner_name = preparer.quote(migration.username)
            # CREATE DATABASE без переиспользования: существующая цель всегда приводит к отказу.
            await management.exec_driver_sql(
                f"CREATE DATABASE {target_name} OWNER {owner_name} TEMPLATE template0"
            )
            await management.exec_driver_sql(
                f"REVOKE CONNECT ON DATABASE {target_name} FROM PUBLIC"
            )
        await run_tool(
            "pg_restore",
            [
                "--no-owner",
                "--no-acl",
                "--exit-on-error",
                "--single-transaction",
                "--no-password",
                "--dbname",
                plan.target_database,
                str(dump),
            ],
            environment=child_environment(plan, migration, plan.target_database, ssl_mode),
        )
        restored_engine = create_async_engine(
            database_url(migration, plan.target_database),
            poolclass=NullPool,
            isolation_level="REPEATABLE READ",
        )
        try:
            async with restored_engine.connect() as restored:
                await restored.execute(text("SET TRANSACTION READ ONLY"))
                copy = await fingerprints(restored)
        finally:
            await restored_engine.dispose()
        if original != copy:
            raise AcceptanceError("restored_data_mismatch")
        report = {
            "mode": "completed",
            "checked_at": datetime.now(UTC).isoformat(),
            **plan.model_dump(mode="json"),
            "source_writes": False,
            "alembic_migrations": False,
            "new_database_created": True,
            "registry_changed": False,
            "data_matches_snapshot": True,
            "tables": original,
            "tools": versions,
            "backup_file": str(dump),
            "external_storage_verified": False,
        }
        with (directory / "verification.json").open("x", encoding="utf-8") as target:
            json.dump(report, target, ensure_ascii=False, indent=2)
        return {key: value for key, value in report.items() if key != "tables"}
    finally:
        await source.dispose()
        await admin.dispose()


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan-file", type=Path, default=DEFAULT_PLAN)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--confirm-target")
    args = parser.parse_args()
    try:
        result = await execute(
            args.plan_file, apply=args.apply, confirmed_target=args.confirm_target
        )
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except Exception as error:
        code = (
            str(error) if isinstance(error, AcceptanceError) else "local_restore_acceptance_failed"
        )
        print(json.dumps({"status": "blocked", "code": code, "automatic_cleanup": False}))
        return 1
    finally:
        await dispose_core_database()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
