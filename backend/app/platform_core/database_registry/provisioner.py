from __future__ import annotations

import asyncio
import os
import re
import sys
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.platform_core.database_registry.models import DatabaseCluster, TenantDatabasePlacement
from app.platform_core.database_registry.ports import SecretProvider

_DATABASE_NAME = re.compile(r"^[a-z][a-z0-9_]{1,62}$")
_TENANT_BASELINE_FILE = Path("migrations_tenant/versions/0001_tenant_baseline.py")


class TenantProvisioningError(RuntimeError):
    def __init__(self, code: str, message: str, *, retryable: bool = True) -> None:
        super().__init__(message)
        self.code = code
        self.retryable = retryable


@dataclass(frozen=True, slots=True)
class TenantProvisioningResult:
    database_created: bool
    schema_revision: str


class TenantDatabaseProvisioner:
    """Provision one tenant DB using separate provisioning and migration credentials."""

    def __init__(
        self,
        *,
        secret_provider: SecretProvider,
        backend_dir: Path | None = None,
        migration_timeout_seconds: int = 1200,
    ) -> None:
        self._secret_provider = secret_provider
        self._backend_dir = backend_dir or Path(__file__).resolve().parents[3]
        self._migration_timeout_seconds = migration_timeout_seconds

    async def provision(
        self,
        cluster: DatabaseCluster,
        placement: TenantDatabasePlacement,
    ) -> TenantProvisioningResult:
        database_name = placement.database_name
        if not _DATABASE_NAME.fullmatch(database_name):
            raise TenantProvisioningError(
                "invalid_database_name",
                "Tenant database name does not satisfy the platform naming policy.",
                retryable=False,
            )

        baseline_file = self._backend_dir / _TENANT_BASELINE_FILE
        if not baseline_file.is_file():
            raise TenantProvisioningError(
                "tenant_baseline_missing",
                "Tenant baseline migration is not present in this application release.",
                retryable=False,
            )

        admin_credentials = await self._secret_provider.resolve(cluster.provisioning_secret_ref)
        migration_credentials = await self._secret_provider.resolve(
            placement.migration_secret_ref
        )
        runtime_credentials = await self._secret_provider.resolve(placement.secret_ref)
        role_names = {
            admin_credentials.username,
            migration_credentials.username,
            runtime_credentials.username,
        }
        if len(role_names) != 3:
            raise TenantProvisioningError(
                "database_roles_not_separated",
                "Provisioning, migration and runtime database roles must be distinct.",
                retryable=False,
            )
        database_created = await self._ensure_database(
            cluster=cluster,
            database_name=database_name,
            owner_username=migration_credentials.username,
            username=admin_credentials.username,
            password=admin_credentials.password,
        )
        tenant_url = URL.create(
            drivername="postgresql+asyncpg",
            username=migration_credentials.username,
            password=migration_credentials.password,
            host=cluster.host,
            port=cluster.port,
            database=database_name,
            query={"ssl": cluster.ssl_mode},
        )
        revision = await self._apply_tenant_migrations(tenant_url)
        await self._ensure_tenant_identity(
            tenant_url,
            tenant_id=placement.tenant_id,
            placement_id=placement.id,
        )
        await self._grant_runtime_access(
            tenant_url,
            migration_username=migration_credentials.username,
            runtime_username=runtime_credentials.username,
        )
        return TenantProvisioningResult(
            database_created=database_created,
            schema_revision=revision,
        )

    async def _ensure_database(
        self,
        *,
        cluster: DatabaseCluster,
        database_name: str,
        owner_username: str,
        username: str,
        password: str,
    ) -> bool:
        admin_url = URL.create(
            drivername="postgresql+asyncpg",
            username=username,
            password=password,
            host=cluster.host,
            port=cluster.port,
            database="postgres",
            query={"ssl": cluster.ssl_mode},
        )
        engine = create_async_engine(
            admin_url,
            isolation_level="AUTOCOMMIT",
            poolclass=NullPool,
        )
        try:
            async with engine.connect() as connection:
                await connection.execute(
                    text("SELECT pg_advisory_lock(hashtextextended(:database_name, 0))"),
                    {"database_name": database_name},
                )
                try:
                    exists = await connection.scalar(
                        text("SELECT 1 FROM pg_database WHERE datname = :database_name"),
                        {"database_name": database_name},
                    )
                    if exists:
                        current_owner = await connection.scalar(
                            text(
                                "SELECT pg_get_userbyid(datdba) FROM pg_database "
                                "WHERE datname = :database_name"
                            ),
                            {"database_name": database_name},
                        )
                        if current_owner != owner_username:
                            raise TenantProvisioningError(
                                "database_owner_mismatch",
                                "Existing tenant database is owned by an unexpected role.",
                                retryable=False,
                            )
                        return False
                    preparer = connection.dialect.identifier_preparer
                    quoted_name = preparer.quote(database_name)
                    quoted_owner = preparer.quote(owner_username)
                    await connection.exec_driver_sql(
                        f"CREATE DATABASE {quoted_name} OWNER {quoted_owner}"
                    )
                    return True
                finally:
                    await connection.execute(
                        text("SELECT pg_advisory_unlock(hashtextextended(:database_name, 0))"),
                        {"database_name": database_name},
                    )
        except TenantProvisioningError:
            raise
        except Exception:
            raise TenantProvisioningError(
                "database_create_failed",
                "PostgreSQL database creation failed; inspect the protected provisioning logs.",
            ) from None
        finally:
            await engine.dispose()

    async def _ensure_tenant_identity(
        self,
        tenant_url: URL,
        *,
        tenant_id: UUID,
        placement_id: UUID,
    ) -> None:
        engine = create_async_engine(tenant_url, poolclass=NullPool, pool_pre_ping=True)
        try:
            async with engine.begin() as connection:
                await connection.execute(
                    text("SELECT pg_advisory_xact_lock(hashtextextended(current_database(), 0))")
                )
                row = (
                    await connection.execute(
                        text(
                            "SELECT tenant_id, placement_id FROM tenant_database_identity "
                            "WHERE singleton_id = 1"
                        )
                    )
                ).one_or_none()
                if row is not None:
                    if row.tenant_id != tenant_id or row.placement_id != placement_id:
                        raise TenantProvisioningError(
                            "tenant_database_identity_mismatch",
                            "Physical tenant database belongs to another tenant or placement.",
                            retryable=False,
                        )
                    return
                await connection.execute(
                    text(
                        "INSERT INTO tenant_database_identity "
                        "(singleton_id, tenant_id, placement_id, database_instance_id) "
                        "VALUES (1, :tenant_id, :placement_id, :instance_id)"
                    ),
                    {
                        "tenant_id": tenant_id,
                        "placement_id": placement_id,
                        "instance_id": uuid4(),
                    },
                )
        except TenantProvisioningError:
            raise
        except Exception:
            raise TenantProvisioningError(
                "tenant_database_identity_failed",
                "Tenant database identity marker could not be verified.",
            ) from None
        finally:
            await engine.dispose()

    async def _grant_runtime_access(
        self,
        tenant_url: URL,
        *,
        migration_username: str,
        runtime_username: str,
    ) -> None:
        engine = create_async_engine(
            tenant_url,
            isolation_level="AUTOCOMMIT",
            poolclass=NullPool,
        )
        try:
            async with engine.connect() as connection:
                preparer = connection.dialect.identifier_preparer
                quoted_database = preparer.quote(tenant_url.database or "")
                quoted_migration_role = preparer.quote(migration_username)
                quoted_runtime_role = preparer.quote(runtime_username)
                statements = (
                    f"GRANT CONNECT ON DATABASE {quoted_database} TO {quoted_runtime_role}",
                    f"GRANT USAGE ON SCHEMA public TO {quoted_runtime_role}",
                    "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public "
                    f"TO {quoted_runtime_role}",
                    "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public "
                    f"TO {quoted_runtime_role}",
                    "ALTER DEFAULT PRIVILEGES FOR ROLE "
                    f"{quoted_migration_role} IN SCHEMA public GRANT SELECT, INSERT, "
                    f"UPDATE, DELETE ON TABLES TO {quoted_runtime_role}",
                    "ALTER DEFAULT PRIVILEGES FOR ROLE "
                    f"{quoted_migration_role} IN SCHEMA public GRANT USAGE, SELECT "
                    f"ON SEQUENCES TO {quoted_runtime_role}",
                    f"REVOKE INSERT, UPDATE, DELETE ON TABLE tenant_database_identity "
                    f"FROM {quoted_runtime_role}",
                )
                for statement in statements:
                    await connection.exec_driver_sql(statement)
        except Exception:
            raise TenantProvisioningError(
                "tenant_runtime_grants_failed",
                "Runtime database permissions could not be applied.",
            ) from None
        finally:
            await engine.dispose()

    async def _apply_tenant_migrations(self, tenant_url: URL) -> str:
        child_environment = os.environ.copy()
        child_environment.pop("CRYSTAL_DATABASE_URL", None)
        child_environment.pop("CRYSTAL_CORE_DATABASE_URL", None)
        child_environment["CRYSTAL_TENANT_DATABASE_URL"] = tenant_url.render_as_string(
            hide_password=False
        )
        command = (
            sys.executable,
            "-m",
            "alembic",
            "-c",
            "alembic-tenant.ini",
            "upgrade",
            "tenant_0001",
        )
        try:
            process = await asyncio.create_subprocess_exec(
                *command,
                cwd=self._backend_dir,
                env=child_environment,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await asyncio.wait_for(
                process.communicate(),
                timeout=self._migration_timeout_seconds,
            )
        except TimeoutError:
            if "process" in locals() and process.returncode is None:
                process.kill()
                await process.wait()
            raise TenantProvisioningError(
                "tenant_migration_timeout",
                "Tenant schema migration exceeded its configured time limit.",
            ) from None
        except asyncio.CancelledError:
            if "process" in locals() and process.returncode is None:
                process.kill()
                await process.wait()
            raise
        except OSError:
            raise TenantProvisioningError(
                "tenant_migration_runner_unavailable",
                "Tenant migration runner could not be started.",
            ) from None

        if process.returncode != 0:
            # Captured output is deliberately not copied into operation records or API errors.
            del stdout, stderr
            raise TenantProvisioningError(
                "tenant_migration_failed",
                "Tenant schema migration failed; inspect protected migration logs.",
            )

        verify_engine = create_async_engine(tenant_url, poolclass=NullPool, pool_pre_ping=True)
        try:
            async with verify_engine.connect() as connection:
                result = await connection.execute(
                    text("SELECT version_num FROM alembic_version_tenant ORDER BY version_num")
                )
                revisions = tuple(sorted(result.scalars().all()))
                if not revisions:
                    raise TenantProvisioningError(
                        "tenant_migration_unverified",
                        "Tenant migration completed without a recorded schema revision.",
                    )
                return ",".join(str(revision) for revision in revisions)
        except TenantProvisioningError:
            raise
        except Exception:
            raise TenantProvisioningError(
                "tenant_migration_unverified",
                "Tenant migration result could not be verified.",
            ) from None
        finally:
            await verify_engine.dispose()
