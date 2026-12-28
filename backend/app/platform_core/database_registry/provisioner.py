from __future__ import annotations

import asyncio
import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.platform_core.database_registry.migrations import (
    MigrationManifestError,
    applied_tenant_revisions,
    get_product_migration_manifest,
    registration_product_migrations,
)
from app.platform_core.database_registry.models import DatabaseCluster, TenantDatabasePlacement
from app.platform_core.database_registry.ports import DatabaseCredentials, SecretProvider
from app.platform_core.product_registry.registry import (
    get_product_manifest,
    list_product_manifests,
)
from app.platform_core.product_registry.registry import (
    manifest_digest as product_manifest_digest,
)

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
        migration_credentials = await self._secret_provider.resolve(placement.migration_secret_ref)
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
        await self._ensure_database_roles(
            cluster,
            tenant_id=placement.tenant_id,
            provisioning_credentials=admin_credentials,
            migration_credentials=migration_credentials,
            runtime_credentials=runtime_credentials,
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

    async def provision_registration_products(
        self,
        cluster: DatabaseCluster,
        placement: TenantDatabasePlacement,
    ) -> frozenset[str]:
        """Устанавливает схемы стартовых продуктов перед записью начальных данных."""
        try:
            migrations = registration_product_migrations(
                list_product_manifests(),
                migration_root=self._backend_dir / "migrations_tenant" / "versions",
            )
        except (MigrationManifestError, OSError, SyntaxError, ValueError):
            raise TenantProvisioningError(
                "registration_product_manifest_invalid",
                "Стартовые продукты не прошли проверку миграционных manifests.",
                retryable=False,
            ) from None
        credentials = await self._secret_provider.resolve(placement.migration_secret_ref)
        tenant_url = URL.create(
            "postgresql+asyncpg",
            username=credentials.username,
            password=credentials.password,
            host=cluster.host,
            port=cluster.port,
            database=placement.database_name,
            query={"ssl": cluster.ssl_mode},
        )
        await self._verify_tenant_identity(
            tenant_url, tenant_id=placement.tenant_id, placement_id=placement.id
        )
        for migration in migrations:
            await self._apply_tenant_migrations(
                tenant_url,
                target_revision=migration.revision_id,
                expected_revision=migration.revision_id,
            )
        return frozenset(migration.product_code for migration in migrations)

    async def migrate_product(
        self,
        cluster: DatabaseCluster,
        placement: TenantDatabasePlacement,
        *,
        product_code: str,
        revision_id: str,
        branch_label: str,
        schema_version: str,
        manifest_version: str,
        manifest_digest: str,
        target_status: str,
        actor_id: UUID,
        operation_id: UUID,
        is_new_install: bool,
    ) -> dict[str, object]:
        """Apply one validated product branch and atomically finalize its Tenant Registry row."""
        migration_root = self._backend_dir / "migrations_tenant" / "versions"
        try:
            migration = get_product_migration_manifest(product_code, migration_root=migration_root)
        except (MigrationManifestError, OSError):
            raise TenantProvisioningError(
                "product_migration_manifest_invalid",
                "Product migration manifest failed release validation.",
                retryable=False,
            ) from None
        product_manifest = get_product_manifest(product_code)
        expected_dependencies = (
            sorted(
                dependency.code
                for dependency in product_manifest.dependencies
                if dependency.kind == "product" and dependency.required
            )
            if product_manifest is not None
            else []
        )
        if (
            product_manifest is None
            or migration.revision_id != revision_id
            or migration.branch_label != branch_label
            or migration.schema_version != schema_version
            or migration.schema_version != manifest_version
            or product_manifest.version != manifest_version
            or product_manifest_digest(product_manifest) != manifest_digest
            or sorted(migration.dependencies) != expected_dependencies
            or target_status not in {"installed", "active", "disabled"}
        ):
            raise TenantProvisioningError(
                "product_migration_request_mismatch",
                "Product migration request does not match the trusted release manifest.",
                retryable=False,
            )

        migration_credentials = await self._secret_provider.resolve(placement.migration_secret_ref)
        runtime_credentials = await self._secret_provider.resolve(placement.secret_ref)
        tenant_url = URL.create(
            drivername="postgresql+asyncpg",
            username=migration_credentials.username,
            password=migration_credentials.password,
            host=cluster.host,
            port=cluster.port,
            database=placement.database_name,
            query={"ssl": cluster.ssl_mode},
        )
        await self._verify_tenant_identity(
            tenant_url, tenant_id=placement.tenant_id, placement_id=placement.id
        )
        target = (
            migration.revision_id if product_code == "crm" else f"{migration.branch_label}@head"
        )
        applied_revisions = await self._apply_tenant_migrations(
            tenant_url,
            target_revision=target,
            expected_revision=migration.revision_id,
        )
        runtime_url = tenant_url.set(
            username=runtime_credentials.username,
            password=runtime_credentials.password,
        )
        await self._finalize_product_installation(
            runtime_url,
            tenant_id=placement.tenant_id,
            product_code=product_code,
            manifest_version=manifest_version,
            manifest_digest=manifest_digest,
            schema_version=schema_version,
            schema_revision=migration.revision_id,
            target_status=target_status,
            actor_id=actor_id,
            operation_id=operation_id,
            is_new_install=is_new_install,
        )
        return {
            "product_code": product_code,
            "schema_version": schema_version,
            "schema_revision": migration.revision_id,
            "tenant_schema_heads": applied_revisions,
        }

    async def rollback_product_installation(
        self,
        cluster: DatabaseCluster,
        placement: TenantDatabasePlacement,
        *,
        product_code: str,
        actor_id: UUID,
        previous_status: str | None,
        is_new_install: bool,
    ) -> None:
        """Restore the pre-migration registry state after a terminal worker failure."""
        credentials = await self._secret_provider.resolve(placement.secret_ref)
        tenant_url = URL.create(
            drivername="postgresql+asyncpg",
            username=credentials.username,
            password=credentials.password,
            host=cluster.host,
            port=cluster.port,
            database=placement.database_name,
            query={"ssl": cluster.ssl_mode},
        )
        engine = create_async_engine(tenant_url, poolclass=NullPool, pool_pre_ping=True)
        try:
            async with engine.begin() as connection:
                if is_new_install:
                    await connection.execute(
                        text(
                            "DELETE FROM tenant_product_configurations "
                            "WHERE tenant_id = :tenant_id AND product_code = :product_code"
                        ),
                        {"tenant_id": placement.tenant_id, "product_code": product_code},
                    )
                    await connection.execute(
                        text(
                            "DELETE FROM tenant_product_installations "
                            "WHERE tenant_id = :tenant_id AND product_code = :product_code "
                            "AND status = 'installing'"
                        ),
                        {"tenant_id": placement.tenant_id, "product_code": product_code},
                    )
                elif previous_status in {"installed", "active", "disabled"}:
                    await connection.execute(
                        text(
                            "UPDATE tenant_product_installations SET status = :status, "
                            "updated_by = :actor_id, updated_at = now() "
                            "WHERE tenant_id = :tenant_id AND product_code = :product_code "
                            "AND status = 'installing'"
                        ),
                        {
                            "status": previous_status,
                            "actor_id": actor_id,
                            "tenant_id": placement.tenant_id,
                            "product_code": product_code,
                        },
                    )
        except Exception:
            raise TenantProvisioningError(
                "product_installation_rollback_failed",
                "Product installation state could not be restored after migration failure.",
            ) from None
        finally:
            await engine.dispose()

    async def _verify_tenant_identity(
        self, tenant_url: URL, *, tenant_id: UUID, placement_id: UUID
    ) -> None:
        engine = create_async_engine(tenant_url, poolclass=NullPool, pool_pre_ping=True)
        try:
            async with engine.connect() as connection:
                row = (
                    await connection.execute(
                        text(
                            "SELECT tenant_id, placement_id FROM tenant_database_identity "
                            "WHERE singleton_id = 1"
                        )
                    )
                ).one_or_none()
                if row is None or row.tenant_id != tenant_id or row.placement_id != placement_id:
                    raise TenantProvisioningError(
                        "tenant_database_identity_mismatch",
                        "Tenant database identity does not match the selected placement.",
                        retryable=False,
                    )
        except TenantProvisioningError:
            raise
        except Exception:
            raise TenantProvisioningError(
                "tenant_database_identity_unavailable",
                "Tenant database identity could not be verified.",
            ) from None
        finally:
            await engine.dispose()

    async def _finalize_product_installation(
        self,
        tenant_url: URL,
        *,
        tenant_id: UUID,
        product_code: str,
        manifest_version: str,
        manifest_digest: str,
        schema_version: str,
        schema_revision: str,
        target_status: str,
        actor_id: UUID,
        operation_id: UUID,
        is_new_install: bool,
    ) -> None:
        engine = create_async_engine(tenant_url, poolclass=NullPool, pool_pre_ping=True)
        try:
            async with engine.begin() as connection:
                result = await connection.execute(
                    text(
                        "UPDATE tenant_product_installations SET "
                        "manifest_version = :manifest_version, manifest_digest = :manifest_digest, "
                        "status = :target_status, updated_by = :actor_id, updated_at = now() "
                        "WHERE tenant_id = :tenant_id AND product_code = :product_code "
                        "AND status = 'installing'"
                    ),
                    {
                        "manifest_version": manifest_version,
                        "manifest_digest": manifest_digest,
                        "target_status": target_status,
                        "actor_id": actor_id,
                        "tenant_id": tenant_id,
                        "product_code": product_code,
                    },
                )
                if result.rowcount != 1:
                    existing = (
                        await connection.execute(
                            text(
                                "SELECT manifest_version, manifest_digest, status "
                                "FROM tenant_product_installations "
                                "WHERE tenant_id = :tenant_id AND product_code = :product_code"
                            ),
                            {"tenant_id": tenant_id, "product_code": product_code},
                        )
                    ).one_or_none()
                    if (
                        existing is None
                        or existing.manifest_version != manifest_version
                        or existing.manifest_digest != manifest_digest
                        or existing.status != target_status
                    ):
                        raise TenantProvisioningError(
                            "product_installation_state_missing",
                            "No matching pending product installation exists for this migration.",
                            retryable=True,
                        )
                    return
                details = json.dumps(
                    {
                        "product_code": product_code,
                        "manifest_version": manifest_version,
                        "schema_revision": schema_revision,
                        "schema_version": schema_version,
                        "operation_id": str(operation_id),
                    },
                    separators=(",", ":"),
                )
                audit_action = "product.installed" if is_new_install else "product.upgraded"
                await connection.execute(
                    text(
                        "INSERT INTO audit_log "
                        "(id, tenant_id, actor_id, action, details, created_at) "
                        "VALUES (:id, :tenant_id, :actor_id, :action, "
                        "CAST(:details AS jsonb), now())"
                    ),
                    {
                        "id": uuid4(),
                        "tenant_id": tenant_id,
                        "actor_id": actor_id,
                        "action": audit_action,
                        "details": details,
                    },
                )
                event_type = (
                    "platform.product.installed" if is_new_install else "platform.product.upgraded"
                )
                await connection.execute(
                    text(
                        "INSERT INTO outbox_events "
                        "(id, tenant_id, event_type, schema_version, producer, occurred_at, "
                        "correlation_id, causation_id, payload, created_at) "
                        "VALUES (:id, :tenant_id, :event_type, 1, "
                        "'platform.product_registry', now(), :operation_id, :operation_id, "
                        "CAST(:payload AS jsonb), now())"
                    ),
                    {
                        "id": uuid4(),
                        "tenant_id": tenant_id,
                        "operation_id": operation_id,
                        "event_type": event_type,
                        "payload": details,
                    },
                )
        except TenantProvisioningError:
            raise
        except Exception:
            raise TenantProvisioningError(
                "product_installation_finalize_failed",
                "Product migration succeeded but its installation state could not be finalized.",
            ) from None
        finally:
            await engine.dispose()

    async def _ensure_database_roles(
        self,
        cluster: DatabaseCluster,
        *,
        tenant_id: UUID,
        provisioning_credentials: DatabaseCredentials,
        migration_credentials: DatabaseCredentials,
        runtime_credentials: DatabaseCredentials,
    ) -> None:
        admin_url = URL.create(
            "postgresql+asyncpg",
            username=provisioning_credentials.username,
            password=provisioning_credentials.password,
            host=cluster.host,
            port=cluster.port,
            database="postgres",
            query={"ssl": cluster.ssl_mode},
        )
        engine = create_async_engine(admin_url, isolation_level="AUTOCOMMIT", poolclass=NullPool)
        roles = (
            (migration_credentials, "migration"),
            (runtime_credentials, "runtime"),
        )
        try:
            async with engine.connect() as connection:
                for credentials, purpose in roles:
                    expected_comment = f"crystal:tenant:{tenant_id}:{purpose}"
                    existing = (
                        await connection.execute(
                            text(
                                "SELECT rolcanlogin, rolsuper, rolcreatedb, rolcreaterole, "
                                "rolreplication, rolbypassrls, "
                                "shobj_description(to_regrole(:role)::oid, 'pg_authid') AS "
                                "role_comment "
                                "FROM pg_roles WHERE rolname = :role"
                            ),
                            {"role": credentials.username},
                        )
                    ).one_or_none()
                    if existing is not None:
                        if (
                            existing.role_comment != expected_comment
                            or not existing.rolcanlogin
                            or existing.rolsuper
                            or existing.rolcreatedb
                            or existing.rolcreaterole
                            or existing.rolreplication
                            or existing.rolbypassrls
                        ):
                            raise TenantProvisioningError(
                                "database_role_identity_conflict",
                                "Existing database role is not a safe role owned by this tenant.",
                                retryable=False,
                            )
                        ddl = await connection.scalar(
                            text(
                                "SELECT format('ALTER ROLE %I WITH LOGIN PASSWORD %L', "
                                "CAST(:role AS text), CAST(:password AS text))"
                            ),
                            {"role": credentials.username, "password": credentials.password},
                        )
                    else:
                        ddl = await connection.scalar(
                            text(
                                "SELECT format('CREATE ROLE %I LOGIN PASSWORD %L', "
                                "CAST(:role AS text), CAST(:password AS text))"
                            ),
                            {"role": credentials.username, "password": credentials.password},
                        )
                    if not isinstance(ddl, str):
                        raise TenantProvisioningError(
                            "database_role_provisioning_failed",
                            "Database role provisioning statement could not be generated.",
                        )
                    await connection.exec_driver_sql(ddl)
                    comment_ddl = await connection.scalar(
                        text(
                            "SELECT format('COMMENT ON ROLE %I IS %L', "
                            "CAST(:role AS text), CAST(:comment AS text))"
                        ),
                        {"role": credentials.username, "comment": expected_comment},
                    )
                    if not isinstance(comment_ddl, str):
                        raise TenantProvisioningError(
                            "database_role_provisioning_failed",
                            "Database role ownership marker could not be generated.",
                        )
                    await connection.exec_driver_sql(comment_ddl)
        except TenantProvisioningError:
            raise
        except Exception:
            raise TenantProvisioningError(
                "database_role_provisioning_failed",
                "Tenant database roles could not be safely provisioned.",
            ) from None
        finally:
            await engine.dispose()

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
                    f"REVOKE CONNECT ON DATABASE {quoted_database} FROM PUBLIC",
                    "REVOKE CREATE ON SCHEMA public FROM PUBLIC",
                    f"GRANT CREATE ON SCHEMA public TO {quoted_migration_role}",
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

    async def _apply_tenant_migrations(
        self,
        tenant_url: URL,
        *,
        target_revision: str = "tenant_0001",
        expected_revision: str | None = None,
    ) -> str:
        required_revision = expected_revision or target_revision
        migration_root = self._backend_dir / "migrations_tenant" / "versions"
        recorded_revisions = await self._read_tenant_schema_heads(tenant_url)
        try:
            applied = applied_tenant_revisions(recorded_revisions, migration_root=migration_root)
        except (MigrationManifestError, OSError, SyntaxError, ValueError):
            raise TenantProvisioningError(
                "tenant_schema_unknown",
                "Записанная версия Tenant DB не соответствует известному графу миграций.",
                retryable=False,
            ) from None
        if required_revision in applied:
            return ",".join(recorded_revisions)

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
            target_revision,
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

        revisions = await self._read_tenant_schema_heads(tenant_url)
        try:
            applied = applied_tenant_revisions(revisions, migration_root=migration_root)
        except (MigrationManifestError, OSError, SyntaxError, ValueError):
            raise TenantProvisioningError(
                "tenant_migration_unverified",
                "Результат миграции не соответствует известному графу ревизий.",
                retryable=False,
            ) from None
        if required_revision not in applied:
            raise TenantProvisioningError(
                "tenant_migration_unverified",
                "Запрошенная ревизия Tenant DB не подтверждена после миграции.",
            )
        return ",".join(revisions)

    async def _read_tenant_schema_heads(self, tenant_url: URL) -> tuple[str, ...]:
        verify_engine = create_async_engine(tenant_url, poolclass=NullPool, pool_pre_ping=True)
        try:
            async with verify_engine.connect() as connection:
                version_table = await connection.scalar(
                    text("SELECT to_regclass('public.alembic_version_tenant')")
                )
                if version_table is None:
                    return ()
                result = await connection.execute(
                    text("SELECT version_num FROM alembic_version_tenant ORDER BY version_num")
                )
                revisions: list[str] = list(result.scalars().all())
                return tuple(sorted(revisions))
        except TenantProvisioningError:
            raise
        except Exception:
            raise TenantProvisioningError(
                "tenant_migration_unverified",
                "Tenant migration result could not be verified.",
            ) from None
        finally:
            await verify_engine.dispose()
