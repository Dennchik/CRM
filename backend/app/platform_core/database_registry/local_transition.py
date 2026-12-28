"""Переход локального проекта на Core DB и отдельные базы организаций."""

import asyncio
import configparser
import json
import os
import secrets
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.core.config import get_settings
from app.platform_core.database_registry.models import DatabaseCluster, TenantDatabasePlacement
from app.platform_core.database_registry.operations import enqueue_operation
from app.platform_core.database_registry.ports import DatabaseCredentials
from app.platform_core.database_registry.runtime import create_secret_provider
from app.platform_core.identity.models import AuthSession, Membership, Organization, User

CORE_DATABASE = "crystal_platform_core"
LOCAL_ADMIN_ROLE = "crystal_tdm_local_admin"
LOCAL_ADMIN_REF = "crystal/local/clusters/default/provisioning"
BACKEND_DIR = Path(__file__).resolve().parents[3]


def _literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _identifier(value: str) -> str:
    return '"' + value.replace('"', '""') + '"'


def _admin_environment() -> dict[str, str]:
    environment = dict(os.environ)
    environment["PGCONNECT_TIMEOUT"] = "5"
    if sys.platform == "win32":
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
                for name in ("PGPASSFILE", "PGSERVICE", "PGSERVICEFILE"):
                    try:
                        value, _ = winreg.QueryValueEx(key, name)
                        if name not in environment and isinstance(value, str):
                            environment[name] = os.path.expandvars(value)
                    except FileNotFoundError:
                        continue
        except FileNotFoundError:
            pass
    return environment


def _admin_sql(host: str, port: int, sql: str) -> str:
    environment = _admin_environment()
    if not environment.get("PGSERVICE"):
        service_file = environment.get("PGSERVICEFILE")
        if not service_file and environment.get("APPDATA"):
            candidate = Path(environment["APPDATA"]) / "postgresql" / ".pg_service.conf"
            if candidate.is_file():
                service_file = str(candidate)
        if service_file:
            services = configparser.ConfigParser(interpolation=None)
            services.read(service_file, encoding="utf-8-sig")
            matches = [
                name
                for name in services.sections()
                if services[name].get("host") == host
                and services[name].get("port", "5432") == str(port)
                and services[name].get("dbname", "postgres") == "postgres"
                and services[name].get("user") == "postgres"
            ]
            if len(matches) == 1:
                environment["PGSERVICEFILE"] = service_file
                environment["PGSERVICE"] = matches[0]
    command = ["psql", "-X", "-w", "-q", "-t", "-A", "-v", "ON_ERROR_STOP=1"]
    command.extend(["-h", host, "-p", str(port), "-d", "postgres"])
    if not environment.get("PGSERVICE"):
        command.extend(["-U", "postgres"])
    result = subprocess.run(
        command, input=sql, env=environment, capture_output=True, text=True, timeout=30
    )
    if result.returncode:
        raise RuntimeError("local_postgres_admin_unavailable")
    return result.stdout.strip()


def _update_runtime(core_url: str, operator_ids: list[str]) -> None:
    path = BACKEND_DIR / ".env"
    replacements = {
        "CRYSTAL_CORE_DATABASE_URL": core_url,
        "CRYSTAL_TDM_DEFAULT_CLUSTER_CODE": "local",
        "CRYSTAL_TDM_WORKER_ENABLED": "false",
        "CRYSTAL_EVENT_WORKER_ENABLED": "true",
        "CRYSTAL_TDM_PLATFORM_ADMIN_USER_IDS": ",".join(operator_ids),
    }
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    output = []
    for line in lines:
        key = line.partition("=")[0].strip()
        if key in replacements:
            output.append(f"{key}={replacements.pop(key)}")
        else:
            output.append(line)
    output.extend(f"{key}={value}" for key, value in replacements.items())
    path.write_text("\n".join(output) + "\n", encoding="utf-8")


async def transition() -> dict[str, object]:
    settings = get_settings()
    if settings.environment != "local" or not settings.database_url:
        raise RuntimeError("local_environment_required")
    source_url = make_url(settings.database_url)
    if source_url.host not in {"localhost", "127.0.0.1", "::1"}:
        raise RuntimeError("local_postgres_required")
    if source_url.database != "crystal_crm":
        raise RuntimeError("unexpected_legacy_database")
    host = source_url.host or ""
    port = source_url.port or 5432
    owner = source_url.username
    if not owner:
        raise RuntimeError("core_owner_required")
    capable = await asyncio.to_thread(
        _admin_sql,
        host,
        port,
        "SELECT rolsuper FROM pg_roles WHERE rolname=current_user;",
    )
    if capable != "t":
        raise RuntimeError("postgres_superuser_required")

    provider = create_secret_provider(settings)
    existing_role = await asyncio.to_thread(
        _admin_sql,
        host,
        port,
        "SELECT coalesce(shobj_description(oid, 'pg_authid'), '') "
        f"FROM pg_roles WHERE rolname={_literal(LOCAL_ADMIN_ROLE)};",
    )
    if existing_role and existing_role != "Crystal local TDM provisioning":
        raise RuntimeError("local_provisioning_role_conflict")
    try:
        admin = await provider.resolve(LOCAL_ADMIN_REF)
    except RuntimeError:
        admin = DatabaseCredentials(LOCAL_ADMIN_ROLE, secrets.token_urlsafe(36))
        await provider.store(LOCAL_ADMIN_REF, admin)
    if admin.username != LOCAL_ADMIN_ROLE:
        raise RuntimeError("unexpected_local_provisioning_role")

    role_name = _identifier(LOCAL_ADMIN_ROLE)
    password = _literal(admin.password)
    role_sql = (
        "SELECT format('CREATE ROLE %I LOGIN SUPERUSER PASSWORD %L', "
        f"{_literal(LOCAL_ADMIN_ROLE)}, {password}) WHERE NOT EXISTS "
        f"(SELECT 1 FROM pg_roles WHERE rolname={_literal(LOCAL_ADMIN_ROLE)}) \\gexec\n"
    )
    # Команда передаётся по stdin psql; credentials не попадают в argv или вывод.
    await asyncio.to_thread(_admin_sql, host, port, role_sql)
    await asyncio.to_thread(
        _admin_sql, host, port, f"ALTER ROLE {role_name} LOGIN SUPERUSER PASSWORD {password};"
    )
    await asyncio.to_thread(
        _admin_sql,
        host,
        port,
        f"COMMENT ON ROLE {role_name} IS 'Crystal local TDM provisioning';",
    )
    await asyncio.to_thread(
        _admin_sql,
        host,
        port,
        "SELECT format('CREATE DATABASE %I OWNER %I', "
        f"{_literal(CORE_DATABASE)}, {_literal(owner)}) "
        f"WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname={_literal(CORE_DATABASE)}) "
        "\\gexec\n",
    )
    for database in ("crystal_crm", "crystal_crm_test", CORE_DATABASE):
        await asyncio.to_thread(
            _admin_sql,
            host,
            port,
            f"REVOKE CONNECT ON DATABASE {_identifier(database)} FROM PUBLIC;",
        )

    core_url = source_url.set(database=CORE_DATABASE)
    environment = {
        **os.environ,
        "CRYSTAL_CORE_DATABASE_URL": core_url.render_as_string(hide_password=False),
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    migration = await asyncio.to_thread(
        subprocess.run,
        [sys.executable, "-m", "alembic", "-c", "alembic-core.ini", "upgrade", "head"],
        cwd=BACKEND_DIR,
        env=environment,
        capture_output=True,
        text=True,
    )
    if migration.returncode:
        raise RuntimeError("core_migration_failed")

    source_engine = create_async_engine(source_url, echo=False)
    core_engine = create_async_engine(core_url, echo=False)
    try:
        async with source_engine.connect() as connection:
            users = [dict(row) for row in (await connection.execute(select(User))).mappings()]
            organizations = [
                dict(row) for row in (await connection.execute(select(Organization))).mappings()
            ]
            memberships = [
                dict(row) for row in (await connection.execute(select(Membership))).mappings()
            ]
            sessions = [
                dict(row) for row in (await connection.execute(select(AuthSession))).mappings()
            ]
        async with AsyncSession(core_engine) as session, session.begin():
            for model, rows in (
                (User, users),
                (Organization, organizations),
                (Membership, memberships),
                (AuthSession, sessions),
            ):
                if rows:
                    if model is Organization:
                        rows = [{**row, "is_active": False} for row in rows]
                    await session.execute(insert(model).values(rows).on_conflict_do_nothing())
            cluster = await session.scalar(
                select(DatabaseCluster).where(DatabaseCluster.code == "local")
            )
            if cluster is None:
                cluster = DatabaseCluster(
                    id=uuid4(),
                    code="local",
                    host=host,
                    port=port,
                    ssl_mode="disable",
                    provisioning_secret_ref=LOCAL_ADMIN_REF,
                    is_active=True,
                )
                session.add(cluster)
                await session.flush()
            provisioned = 0
            for organization in organizations:
                active = [
                    member
                    for member in memberships
                    if member["tenant_id"] == organization["id"] and member["is_active"]
                ]
                if not active:
                    continue
                owner_member = next(
                    (member for member in active if member["role_code"] == "owner"), active[0]
                )
                tenant_id = organization["id"]
                placement = await session.scalar(
                    select(TenantDatabasePlacement).where(
                        TenantDatabasePlacement.tenant_id == tenant_id
                    )
                )
                if placement is None:
                    suffix = tenant_id.hex[:16]
                    migration_ref = f"crystal/tenants/{tenant_id}/migration"
                    runtime_ref = f"crystal/tenants/{tenant_id}/runtime"
                    await provider.store(
                        migration_ref,
                        DatabaseCredentials(f"crystal_m_{suffix}", secrets.token_urlsafe(36)),
                    )
                    await provider.store(
                        runtime_ref,
                        DatabaseCredentials(f"crystal_r_{suffix}", secrets.token_urlsafe(36)),
                    )
                    placement = TenantDatabasePlacement(
                        id=uuid4(),
                        tenant_id=tenant_id,
                        cluster_id=cluster.id,
                        database_name=f"crystal_tenant_{tenant_id.hex}",
                        migration_secret_ref=migration_ref,
                        secret_ref=runtime_ref,
                        status="provisioning",
                    )
                    session.add(placement)
                    await session.flush()
                if placement.status == "ready":
                    continue
                await enqueue_operation(
                    session,
                    idempotency_key=f"tenant-provision:{tenant_id}",
                    tenant_id=tenant_id,
                    placement_id=placement.id,
                    operation_type="provision",
                    payload={
                        "registration": {
                            "owner_user_id": str(owner_member["user_id"]),
                            "organization_id": str(tenant_id),
                        }
                    },
                    requested_by=owner_member["user_id"],
                )
                provisioned += 1
        _update_runtime(
            core_url.render_as_string(hide_password=False),
            [str(user["id"]) for user in users if user["is_active"]][:2],
        )
        return {
            "core_database": CORE_DATABASE,
            "preserved_users": len(users),
            "queued_tenants": provisioned,
        }
    finally:
        await source_engine.dispose()
        await core_engine.dispose()


if __name__ == "__main__":
    try:
        print(json.dumps(asyncio.run(transition())))
    except Exception as error:
        print(
            json.dumps(
                {
                    "status": "blocked",
                    "code": str(error) if type(error) is RuntimeError else type(error).__name__,
                }
            )
        )
        raise SystemExit(1) from None
