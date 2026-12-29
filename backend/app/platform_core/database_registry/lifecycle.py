"""Tenant database validation, backup, restore, move and decommission workflows."""

from __future__ import annotations

import asyncio
import hashlib
import os
import re
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.modules.identity_access.models import MembershipDeactivationAssignment
from app.platform_core.database_registry.artifacts import (
    BackupArtifact,
    S3BackupArtifactStore,
)
from app.platform_core.database_registry.models import (
    DatabaseCluster,
    TenantDatabasePlacement,
)
from app.platform_core.database_registry.ports import DatabaseCredentials, SecretProvider
from app.platform_core.database_registry.provisioner import TenantProvisioningError
from app.platform_core.identity.models import Organization

_DATABASE_NAME = re.compile(r"^[a-z][a-z0-9_]{1,62}$")


class TenantDatabaseLifecycleService:
    def __init__(
        self,
        *,
        core_session_factory: async_sessionmaker[AsyncSession],
        secret_provider: SecretProvider,
        artifact_store: S3BackupArtifactStore | None,
        command_timeout_seconds: int = 3600,
        connection_drain_seconds: int = 60,
        temp_dir: str | None = None,
    ) -> None:
        self._core_session_factory = core_session_factory
        self._secret_provider = secret_provider
        self._artifact_store = artifact_store
        self._command_timeout_seconds = command_timeout_seconds
        self._connection_drain_seconds = connection_drain_seconds
        self._temp_dir = temp_dir

    def _require_store(self) -> S3BackupArtifactStore:
        if self._artifact_store is None:
            raise TenantProvisioningError(
                "backup_storage_not_configured",
                "Encrypted tenant backup storage is not configured.",
                retryable=False,
            )
        return self._artifact_store

    async def _url(self, cluster: DatabaseCluster, database_name: str, secret_ref: str) -> URL:
        credentials = await self._secret_provider.resolve(secret_ref)
        return URL.create(
            "postgresql+asyncpg",
            username=credentials.username,
            password=credentials.password,
            host=cluster.host,
            port=cluster.port,
            database=database_name,
            query={"ssl": cluster.ssl_mode},
        )

    async def _admin_credentials(self, cluster: DatabaseCluster) -> DatabaseCredentials:
        return await self._secret_provider.resolve(cluster.provisioning_secret_ref)

    async def _verify_identity(
        self, url: URL, *, tenant_id: UUID, placement_id: UUID
    ) -> dict[str, str]:
        engine = create_async_engine(url, poolclass=NullPool, pool_pre_ping=True)
        try:
            async with engine.connect() as connection:
                identity = (
                    await connection.execute(
                        text(
                            "SELECT tenant_id::text, placement_id::text, "
                            "database_instance_id::text FROM tenant_database_identity "
                            "WHERE singleton_id = 1"
                        )
                    )
                ).one_or_none()
                if (
                    identity is None
                    or identity.tenant_id != str(tenant_id)
                    or identity.placement_id != str(placement_id)
                ):
                    raise TenantProvisioningError(
                        "tenant_database_identity_mismatch",
                        "Tenant database identity does not match the selected placement.",
                        retryable=False,
                    )
                return {
                    "tenant_id": identity.tenant_id,
                    "placement_id": identity.placement_id,
                    "database_instance_id": identity.database_instance_id,
                }
        except TenantProvisioningError:
            raise
        except Exception:
            raise TenantProvisioningError(
                "tenant_database_identity_unavailable",
                "Tenant database identity could not be verified.",
            ) from None
        finally:
            await engine.dispose()

    async def _enter_maintenance(
        self,
        placement: TenantDatabasePlacement,
        *,
        expected_cluster_id: UUID,
        expected_database_name: str,
        state: str,
    ) -> None:
        async with self._core_session_factory() as session:
            async with session.begin():
                current = await session.scalar(
                    select(TenantDatabasePlacement)
                    .where(TenantDatabasePlacement.id == placement.id)
                    .with_for_update()
                )
                if (
                    current is None
                    or current.tenant_id != placement.tenant_id
                    or current.cluster_id != expected_cluster_id
                    or current.database_name != expected_database_name
                    or current.status not in {"ready", state}
                ):
                    raise TenantProvisioningError(
                        "tenant_maintenance_state_conflict",
                        "Tenant placement changed before the maintenance window could be acquired.",
                        retryable=False,
                    )
                current.status = state

    async def _drain_tenant_connections(self, cluster: DatabaseCluster, database_name: str) -> None:
        admin = await self._admin_credentials(cluster)
        admin_url = URL.create(
            "postgresql+asyncpg",
            username=admin.username,
            password=admin.password,
            host=cluster.host,
            port=cluster.port,
            database="postgres",
            query={"ssl": cluster.ssl_mode},
        )
        engine = create_async_engine(admin_url, isolation_level="AUTOCOMMIT", poolclass=NullPool)
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self._connection_drain_seconds
        try:
            async with engine.connect() as connection:
                while True:
                    active = await connection.scalar(
                        text(
                            "SELECT count(*) FROM pg_stat_activity "
                            "WHERE datname = :database_name "
                            "AND backend_type = 'client backend' "
                            "AND pid <> pg_backend_pid() "
                            "AND state IS DISTINCT FROM 'idle'"
                        ),
                        {"database_name": database_name},
                    )
                    if int(active or 0) == 0:
                        break
                    if loop.time() >= deadline:
                        raise TenantProvisioningError(
                            "tenant_connection_drain_timeout",
                            "Active Tenant DB transactions did not drain before the maintenance "
                            "deadline.",
                        )
                    await asyncio.sleep(1)
                await connection.execute(
                    text(
                        "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                        "WHERE datname = :database_name "
                        "AND backend_type = 'client backend' "
                        "AND pid <> pg_backend_pid()"
                    ),
                    {"database_name": database_name},
                )
        except TenantProvisioningError:
            raise
        except Exception:
            raise TenantProvisioningError(
                "tenant_connection_drain_failed",
                "Tenant database connections could not be safely drained.",
            ) from None
        finally:
            await engine.dispose()

    async def release_maintenance_if_source_valid(
        self, cluster: DatabaseCluster, placement_id: UUID
    ) -> bool:
        async with self._core_session_factory() as session:
            placement = await session.get(TenantDatabasePlacement, placement_id)
            if (
                placement is None
                or placement.cluster_id != cluster.id
                or placement.status not in {"moving", "restoring"}
            ):
                return False
            tenant_id = placement.tenant_id
            database_name = placement.database_name
        try:
            await self.validate(cluster, placement)
            async with self._core_session_factory() as session:
                async with session.begin():
                    current = await session.scalar(
                        select(TenantDatabasePlacement)
                        .where(TenantDatabasePlacement.id == placement_id)
                        .with_for_update()
                    )
                    if (
                        current is None
                        or current.tenant_id != tenant_id
                        or current.cluster_id != cluster.id
                        or current.database_name != database_name
                        or current.status not in {"moving", "restoring"}
                    ):
                        return False
                    current.status = "ready"
                    return True
        except Exception:
            return False

    async def validate(
        self, cluster: DatabaseCluster, placement: TenantDatabasePlacement
    ) -> dict[str, object]:
        runtime_credentials = await self._secret_provider.resolve(placement.secret_ref)
        migration_credentials = await self._secret_provider.resolve(placement.migration_secret_ref)
        provisioning_credentials = await self._secret_provider.resolve(
            cluster.provisioning_secret_ref
        )
        if (
            len(
                {
                    runtime_credentials.username,
                    migration_credentials.username,
                    provisioning_credentials.username,
                }
            )
            != 3
        ):
            raise TenantProvisioningError(
                "database_roles_not_separated",
                "Provisioning, migration and runtime database roles must be distinct.",
                retryable=False,
            )
        migration_url = await self._url(
            cluster, placement.database_name, placement.migration_secret_ref
        )
        migration_engine = create_async_engine(
            migration_url, poolclass=NullPool, pool_pre_ping=True
        )
        try:
            async with migration_engine.connect() as connection:
                migration_facts = (
                    await connection.execute(
                        text(
                            "SELECT current_user AS role_name, "
                            "pg_roles.rolsuper AS is_superuser, "
                            "pg_roles.rolcreatedb AS can_create_database, "
                            "pg_roles.rolcreaterole AS can_create_roles, "
                            "pg_roles.rolbypassrls AS bypass_rls, "
                            "pg_roles.rolreplication AS can_replicate, "
                            "current_setting('server_version_num')::int AS server_version_num, "
                            "has_schema_privilege(current_user, 'public', 'CREATE') AS "
                            "can_create_schema, "
                            "(SELECT count(*) FROM pg_database d "
                            "WHERE d.datname LIKE 'crystal_%' AND d.datname <> current_database() "
                            "AND has_database_privilege(current_user, d.datname, 'CONNECT')) "
                            "AS other_tenant_database_connects, "
                            "(SELECT pg_get_userbyid(datdba) FROM pg_database "
                            "WHERE datname = current_database()) AS database_owner "
                            "FROM pg_roles WHERE rolname = current_user"
                        )
                    )
                ).one()
                if (
                    migration_facts.is_superuser
                    or migration_facts.can_create_database
                    or migration_facts.can_create_roles
                    or migration_facts.bypass_rls
                    or migration_facts.can_replicate
                    or migration_facts.server_version_num < 150000
                    or not migration_facts.can_create_schema
                    or migration_facts.database_owner != migration_credentials.username
                    or migration_facts.role_name != migration_credentials.username
                    or migration_facts.other_tenant_database_connects > 0
                ):
                    raise TenantProvisioningError(
                        "tenant_migration_role_invalid",
                        "Tenant migration role violates the platform privilege policy.",
                        retryable=False,
                    )
        except TenantProvisioningError:
            raise
        except Exception:
            raise TenantProvisioningError(
                "tenant_migration_role_unavailable",
                "Tenant migration role could not be validated.",
            ) from None
        finally:
            await migration_engine.dispose()

        provisioning_url = URL.create(
            "postgresql+asyncpg",
            username=provisioning_credentials.username,
            password=provisioning_credentials.password,
            host=cluster.host,
            port=cluster.port,
            database="postgres",
            query={"ssl": cluster.ssl_mode},
        )
        provisioning_engine = create_async_engine(
            provisioning_url, poolclass=NullPool, pool_pre_ping=True
        )
        try:
            async with provisioning_engine.connect() as connection:
                provisioning_facts = (
                    await connection.execute(
                        text(
                            "SELECT rolsuper, rolcreatedb, rolcreaterole "
                            "FROM pg_roles WHERE rolname = current_user"
                        )
                    )
                ).one()
                if not provisioning_facts.rolsuper:
                    raise TenantProvisioningError(
                        "cluster_provisioning_role_invalid",
                        "TDM cluster provisioning credentials must use a dedicated PostgreSQL "
                        "superuser.",
                        retryable=False,
                    )
        except TenantProvisioningError:
            raise
        except Exception:
            raise TenantProvisioningError(
                "cluster_provisioning_role_unavailable",
                "Cluster provisioning credentials could not be validated.",
            ) from None
        finally:
            await provisioning_engine.dispose()

        runtime_url = await self._url(cluster, placement.database_name, placement.secret_ref)
        identity = await self._verify_identity(
            runtime_url, tenant_id=placement.tenant_id, placement_id=placement.id
        )
        engine = create_async_engine(runtime_url, poolclass=NullPool, pool_pre_ping=True)
        try:
            async with engine.connect() as connection:
                facts = (
                    await connection.execute(
                        text(
                            "SELECT current_database() AS database_name, current_user AS "
                            "role_name, "
                            "current_setting('server_version_num')::integer AS server_version_num, "
                            "pg_roles.rolsuper AS is_superuser, "
                            "pg_roles.rolcreatedb AS can_create_database, "
                            "pg_roles.rolcreaterole AS can_create_roles, "
                            "pg_roles.rolreplication AS can_replicate, "
                            "pg_roles.rolbypassrls AS bypass_rls, "
                            "has_database_privilege(current_user, current_database(), 'CONNECT') "
                            "AS can_connect, "
                            "has_schema_privilege(current_user, 'public', 'USAGE') AS "
                            "schema_usage, "
                            "has_schema_privilege(current_user, 'public', 'CREATE') AS "
                            "schema_create, "
                            "has_table_privilege(current_user, 'tenant_database_identity', "
                            "'UPDATE') "
                            "AS can_update_identity, "
                            "(SELECT count(*) FROM pg_database d "
                            "WHERE d.datname LIKE 'crystal_%' AND d.datname <> current_database() "
                            "AND has_database_privilege(current_user, d.datname, 'CONNECT')) "
                            "AS other_tenant_database_connects "
                            "FROM pg_roles WHERE rolname = current_user"
                        )
                    )
                ).one()
                if (
                    facts.role_name != runtime_credentials.username
                    or facts.is_superuser
                    or facts.can_create_database
                    or facts.can_create_roles
                    or facts.can_replicate
                    or facts.bypass_rls
                    or not facts.can_connect
                    or not facts.schema_usage
                    or facts.schema_create
                    or facts.other_tenant_database_connects > 0
                ):
                    raise TenantProvisioningError(
                        "tenant_runtime_role_invalid",
                        "Tenant runtime role violates the platform privilege policy.",
                        retryable=False,
                    )
                if facts.can_update_identity:
                    raise TenantProvisioningError(
                        "tenant_identity_mutable",
                        "Tenant runtime role can modify the immutable database identity marker.",
                        retryable=False,
                    )
                revisions: list[str] = list(
                    (
                        await connection.execute(
                            text(
                                "SELECT version_num FROM alembic_version_tenant ORDER BY "
                                "version_num"
                            )
                        )
                    ).scalars()
                )
                if not revisions:
                    raise TenantProvisioningError(
                        "tenant_schema_unversioned",
                        "Tenant database has no recorded schema revision.",
                        retryable=False,
                    )
                return {
                    "database_name": facts.database_name,
                    "runtime_role": facts.role_name,
                    "server_version_num": facts.server_version_num,
                    "schema_revisions": [str(item) for item in revisions],
                    "identity": identity,
                    "runtime_privileges_valid": True,
                }
        except TenantProvisioningError:
            raise
        except Exception:
            raise TenantProvisioningError(
                "tenant_database_validation_failed",
                "Tenant database validation failed.",
            ) from None
        finally:
            await engine.dispose()

    async def _run_pg_tool(
        self,
        executable: str,
        arguments: list[str],
        *,
        cluster: DatabaseCluster,
        database_name: str,
        username: str,
        password: str,
    ) -> None:
        env = {
            key: value
            for key in ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP")
            if (value := os.environ.get(key))
        }
        env.update(
            {
                "PGHOST": cluster.host,
                "PGPORT": str(cluster.port),
                "PGUSER": username,
                "PGPASSWORD": password,
                "PGDATABASE": database_name,
                "PGSSLMODE": cluster.ssl_mode,
            }
        )
        try:
            process = await asyncio.create_subprocess_exec(
                executable,
                *arguments,
                env=env,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            await asyncio.wait_for(process.wait(), timeout=self._command_timeout_seconds)
        except TimeoutError:
            if "process" in locals() and process.returncode is None:
                process.kill()
                await process.wait()
            raise TenantProvisioningError(
                "tenant_database_command_timeout",
                "Tenant database maintenance command exceeded its time limit.",
            ) from None
        except asyncio.CancelledError:
            if "process" in locals() and process.returncode is None:
                process.kill()
                await process.wait()
            raise
        except OSError:
            raise TenantProvisioningError(
                "tenant_database_tool_unavailable",
                "Required PostgreSQL maintenance tools are not available.",
                retryable=False,
            ) from None
        if process.returncode != 0:
            raise TenantProvisioningError(
                "tenant_database_command_failed",
                "Tenant database maintenance command failed.",
            )

    async def _ensure_target_roles(
        self,
        cluster: DatabaseCluster,
        *,
        tenant_id: UUID,
        migration: DatabaseCredentials,
        runtime: DatabaseCredentials,
    ) -> None:
        admin = await self._admin_credentials(cluster)
        if len({admin.username, migration.username, runtime.username}) != 3:
            raise TenantProvisioningError(
                "database_roles_not_separated",
                "Provisioning, migration and runtime roles must be distinct.",
                retryable=False,
            )
        admin_url = URL.create(
            "postgresql+asyncpg",
            username=admin.username,
            password=admin.password,
            host=cluster.host,
            port=cluster.port,
            database="postgres",
            query={"ssl": cluster.ssl_mode},
        )
        engine = create_async_engine(admin_url, isolation_level="AUTOCOMMIT", poolclass=NullPool)
        try:
            async with engine.connect() as connection:
                for credentials, purpose in (
                    (migration, "migration"),
                    (runtime, "runtime"),
                ):
                    expected_comment = f"crystal:tenant:{tenant_id}:{purpose}"
                    existing = (
                        await connection.execute(
                            text(
                                "SELECT rolcanlogin, rolsuper, rolcreatedb, rolcreaterole, "
                                "rolreplication, rolbypassrls, "
                                "shobj_description(to_regrole(:role)::oid, 'pg_authid') "
                                "AS role_comment FROM pg_roles WHERE rolname=:role"
                            ),
                            {"role": credentials.username},
                        )
                    ).one_or_none()
                    if existing is not None and (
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
                            "Target cluster contains a role not owned by this tenant.",
                            retryable=False,
                        )
                    action = "ALTER" if existing is not None else "CREATE"
                    ddl = await connection.scalar(
                        text(
                            "SELECT format('"
                            + (
                                "ALTER ROLE %I WITH LOGIN PASSWORD %L"
                                if action == "ALTER"
                                else "CREATE ROLE %I LOGIN PASSWORD %L"
                            )
                            + "', CAST(:role AS text), CAST(:password AS text))"
                        ),
                        {"role": credentials.username, "password": credentials.password},
                    )
                    comment_ddl = await connection.scalar(
                        text(
                            "SELECT format('COMMENT ON ROLE %I IS %L', "
                            "CAST(:role AS text), CAST(:comment AS text))"
                        ),
                        {"role": credentials.username, "comment": expected_comment},
                    )
                    if not isinstance(ddl, str) or not isinstance(comment_ddl, str):
                        raise TenantProvisioningError(
                            "database_role_provisioning_failed",
                            "Target database role statements could not be generated.",
                        )
                    await connection.exec_driver_sql(ddl)
                    await connection.exec_driver_sql(comment_ddl)
        except TenantProvisioningError:
            raise
        except Exception:
            raise TenantProvisioningError(
                "database_role_provisioning_failed",
                "Tenant database roles could not be provisioned on the target cluster.",
            ) from None
        finally:
            await engine.dispose()

    async def _create_database(
        self,
        cluster: DatabaseCluster,
        database_name: str,
        owner_username: str,
    ) -> bool:
        if not _DATABASE_NAME.fullmatch(database_name):
            raise TenantProvisioningError(
                "invalid_database_name",
                "Target database name does not satisfy the platform naming policy.",
                retryable=False,
            )
        admin = await self._admin_credentials(cluster)
        if admin.username == owner_username:
            raise TenantProvisioningError(
                "database_roles_not_separated",
                "Provisioning and migration database roles must be distinct.",
                retryable=False,
            )
        admin_url = URL.create(
            "postgresql+asyncpg",
            username=admin.username,
            password=admin.password,
            host=cluster.host,
            port=cluster.port,
            database="postgres",
            query={"ssl": cluster.ssl_mode},
        )
        engine = create_async_engine(admin_url, isolation_level="AUTOCOMMIT", poolclass=NullPool)
        try:
            async with engine.connect() as connection:
                await connection.execute(
                    text("SELECT pg_advisory_lock(hashtextextended(:db, 0))"),
                    {"db": database_name},
                )
                try:
                    owner = await connection.scalar(
                        text("SELECT pg_get_userbyid(datdba) FROM pg_database WHERE datname=:db"),
                        {"db": database_name},
                    )
                    if owner is not None:
                        if owner != owner_username:
                            raise TenantProvisioningError(
                                "target_database_owner_mismatch",
                                "Existing target database has an unexpected owner.",
                                retryable=False,
                            )
                        return False
                    preparer = connection.dialect.identifier_preparer
                    await connection.exec_driver_sql(
                        f"CREATE DATABASE {preparer.quote(database_name)} "
                        f"OWNER {preparer.quote(owner_username)}"
                    )
                    return True
                finally:
                    await connection.execute(
                        text("SELECT pg_advisory_unlock(hashtextextended(:db, 0))"),
                        {"db": database_name},
                    )
        except TenantProvisioningError:
            raise
        except Exception:
            raise TenantProvisioningError(
                "target_database_create_failed",
                "Target tenant database could not be created.",
            ) from None
        finally:
            await engine.dispose()

    async def backup(
        self,
        cluster: DatabaseCluster,
        placement: TenantDatabasePlacement,
        *,
        operation_id: UUID,
    ) -> dict[str, object]:
        store = self._require_store()
        source = await self._url(cluster, placement.database_name, placement.migration_secret_ref)
        identity = await self._verify_identity(
            source, tenant_id=placement.tenant_id, placement_id=placement.id
        )
        key = store.object_key(str(placement.tenant_id), str(operation_id))
        existing = await store.head(key)
        if existing is not None:
            if (
                existing["tenant_id"] != str(placement.tenant_id)
                or existing["placement_id"] != str(placement.id)
                or existing["database_instance_id"] != identity["database_instance_id"]
                or existing["object_lock_mode"] != "GOVERNANCE"
                or not existing["retention_until"]
                or not re.fullmatch(r"[a-f0-9]{64}", existing["sha256"])
            ):
                raise TenantProvisioningError(
                    "backup_artifact_conflict",
                    "Existing backup artifact does not match the requested tenant database.",
                    retryable=False,
                )
            return {
                "object_key": key,
                "sha256": existing["sha256"],
                "size_bytes": int(existing["size_bytes"]),
                "database_instance_id": identity["database_instance_id"],
                "idempotent_reuse": True,
            }

        credentials = await self._secret_provider.resolve(placement.migration_secret_ref)
        with tempfile.TemporaryDirectory(dir=self._temp_dir) as directory:
            dump_path = Path(directory) / "tenant.dump"
            await self._run_pg_tool(
                "pg_dump",
                [
                    "--format=custom",
                    "--compress=6",
                    "--no-owner",
                    "--no-acl",
                    "--no-password",
                    "--file",
                    str(dump_path),
                    "--dbname",
                    placement.database_name,
                ],
                cluster=cluster,
                database_name=placement.database_name,
                username=credentials.username,
                password=credentials.password,
            )
            digest = hashlib.sha256()
            size = 0
            with dump_path.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
                    size += len(chunk)
            artifact = BackupArtifact(
                object_key=key,
                sha256=digest.hexdigest(),
                size_bytes=size,
                tenant_id=str(placement.tenant_id),
                placement_id=str(placement.id),
                database_instance_id=identity["database_instance_id"],
            )
            await store.put_file(dump_path, artifact)
        return {
            "object_key": key,
            "sha256": artifact.sha256,
            "size_bytes": artifact.size_bytes,
            "database_instance_id": artifact.database_instance_id,
            "idempotent_reuse": False,
        }

    async def _restore_artifact(
        self,
        cluster: DatabaseCluster,
        placement: TenantDatabasePlacement,
        *,
        object_key: str,
        expected_sha256: str,
        target_database_name: str,
        target_migration_secret_ref: str,
        target_runtime_secret_ref: str,
        expected_database_instance_id: str,
    ) -> dict[str, object]:
        store = self._require_store()
        metadata = await store.head(object_key)
        if (
            metadata is None
            or metadata["tenant_id"] != str(placement.tenant_id)
            or metadata["placement_id"] != str(placement.id)
            or metadata["sha256"] != expected_sha256
            or metadata["database_instance_id"] != expected_database_instance_id
            or not metadata["kms_key_id"]
            or metadata["object_lock_mode"] != "GOVERNANCE"
            or not metadata["retention_until"]
        ):
            raise TenantProvisioningError(
                "backup_artifact_metadata_invalid",
                "Backup artifact metadata does not match the restore request.",
                retryable=False,
            )
        migration = await self._secret_provider.resolve(target_migration_secret_ref)
        runtime = await self._secret_provider.resolve(target_runtime_secret_ref)
        await self._ensure_target_roles(
            cluster,
            tenant_id=placement.tenant_id,
            migration=migration,
            runtime=runtime,
        )
        database_created = await self._create_database(
            cluster, target_database_name, migration.username
        )
        target_url = await self._url(cluster, target_database_name, target_migration_secret_ref)
        if not database_created:
            try:
                identity = await self._verify_identity(
                    target_url, tenant_id=placement.tenant_id, placement_id=placement.id
                )
                verify_engine = create_async_engine(target_url, poolclass=NullPool)
                try:
                    async with verify_engine.connect() as connection:
                        revisions: list[str] = list(
                            (
                                await connection.execute(
                                    text("SELECT version_num FROM alembic_version_tenant")
                                )
                            ).scalars()
                        )
                        if not revisions:
                            raise RuntimeError("Restore target has no completed schema revision.")
                finally:
                    await verify_engine.dispose()
                await self._grant_restored_runtime_access(
                    target_url,
                    database_name=target_database_name,
                    migration_username=migration.username,
                    runtime_username=runtime.username,
                )
            except TenantProvisioningError:
                raise
            except Exception:
                raise TenantProvisioningError(
                    "restore_target_not_empty",
                    "Existing restore target is not a complete, verified tenant database.",
                    retryable=False,
                ) from None
            return {
                "database_name": target_database_name,
                "database_instance_id": identity["database_instance_id"],
                "already_restored": True,
            }

        with tempfile.TemporaryDirectory(dir=self._temp_dir) as directory:
            dump_path = Path(directory) / "tenant.dump"
            await store.download(object_key, dump_path)
            digest = hashlib.sha256()
            size = 0
            with dump_path.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
                    size += len(chunk)
            if digest.hexdigest() != expected_sha256:
                raise TenantProvisioningError(
                    "backup_checksum_mismatch",
                    "Backup artifact checksum verification failed.",
                    retryable=False,
                )
            await self._run_pg_tool(
                "pg_restore",
                [
                    "--exit-on-error",
                    "--single-transaction",
                    "--no-owner",
                    "--no-acl",
                    "--no-password",
                    "--dbname",
                    target_database_name,
                    str(dump_path),
                ],
                cluster=cluster,
                database_name=target_database_name,
                username=migration.username,
                password=migration.password,
            )
        identity = await self._verify_identity(
            target_url, tenant_id=placement.tenant_id, placement_id=placement.id
        )
        await self._grant_restored_runtime_access(
            target_url,
            database_name=target_database_name,
            migration_username=migration.username,
            runtime_username=runtime.username,
        )
        return {
            "database_name": target_database_name,
            "database_instance_id": identity["database_instance_id"],
            "already_restored": False,
        }

    async def _grant_restored_runtime_access(
        self,
        target_url: URL,
        *,
        database_name: str,
        migration_username: str,
        runtime_username: str,
    ) -> None:
        engine = create_async_engine(
            target_url,
            isolation_level="AUTOCOMMIT",
            poolclass=NullPool,
        )
        try:
            async with engine.connect() as connection:
                preparer = connection.dialect.identifier_preparer
                role = preparer.quote(runtime_username)
                migration_role = preparer.quote(migration_username)
                await connection.exec_driver_sql(
                    f"REVOKE CONNECT ON DATABASE {preparer.quote(database_name)} FROM PUBLIC"
                )
                await connection.exec_driver_sql("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
                await connection.exec_driver_sql(
                    f"GRANT CREATE ON SCHEMA public TO {migration_role}"
                )
                await connection.exec_driver_sql(
                    f"GRANT CONNECT ON DATABASE {preparer.quote(database_name)} TO {role}"
                )
                await connection.exec_driver_sql(f"GRANT USAGE ON SCHEMA public TO {role}")
                await connection.exec_driver_sql(
                    f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {role}"
                )
                await connection.exec_driver_sql(
                    f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {role}"
                )
                await connection.exec_driver_sql(
                    f"ALTER DEFAULT PRIVILEGES FOR ROLE {migration_role} IN SCHEMA public "
                    f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {role}"
                )
                await connection.exec_driver_sql(
                    f"ALTER DEFAULT PRIVILEGES FOR ROLE {migration_role} IN SCHEMA public "
                    f"GRANT USAGE, SELECT ON SEQUENCES TO {role}"
                )
                await connection.exec_driver_sql(
                    f"REVOKE INSERT, UPDATE, DELETE ON TABLE tenant_database_identity FROM {role}"
                )
        except Exception:
            raise TenantProvisioningError(
                "tenant_runtime_grants_failed",
                "Runtime database permissions could not be applied after restore.",
            ) from None
        finally:
            await engine.dispose()

    async def restore(
        self,
        cluster: DatabaseCluster,
        placement: TenantDatabasePlacement,
        *,
        object_key: str,
        sha256: str,
        database_instance_id: str,
        target_database_name: str,
        operation_id: UUID,
    ) -> dict[str, object]:
        expected_target_name = f"crystal_restore_{operation_id.hex[:16]}"
        if target_database_name != expected_target_name:
            raise TenantProvisioningError(
                "restore_target_name_invalid",
                "Restore target database name must be derived from its operation ID.",
                retryable=False,
            )
        async with self._core_session_factory() as session:
            current = await session.get(TenantDatabasePlacement, placement.id)
            if (
                current is not None
                and current.tenant_id == placement.tenant_id
                and current.database_name == target_database_name
            ):
                await self.validate(cluster, current)
                return {
                    "database_name": target_database_name,
                    "idempotent_cutover": True,
                    "operation_id": str(operation_id),
                }
        if target_database_name == placement.database_name:
            raise TenantProvisioningError(
                "restore_requires_separate_target",
                "Restore must build and verify a separate database before cutover.",
                retryable=False,
            )
        result = await self._restore_artifact(
            cluster,
            placement,
            object_key=object_key,
            expected_sha256=sha256,
            target_database_name=target_database_name,
            target_migration_secret_ref=placement.migration_secret_ref,
            target_runtime_secret_ref=placement.secret_ref,
            expected_database_instance_id=database_instance_id,
        )
        await self._enter_maintenance(
            placement,
            expected_cluster_id=cluster.id,
            expected_database_name=placement.database_name,
            state="restoring",
        )
        await self._drain_tenant_connections(cluster, placement.database_name)
        async with self._core_session_factory() as session:
            async with session.begin():
                current = await session.scalar(
                    select(TenantDatabasePlacement)
                    .where(TenantDatabasePlacement.id == placement.id)
                    .with_for_update()
                )
                if (
                    current is None
                    or current.tenant_id != placement.tenant_id
                    or current.cluster_id != cluster.id
                ):
                    raise TenantProvisioningError(
                        "placement_not_found",
                        "Tenant placement disappeared or changed during restore.",
                        retryable=False,
                    )
                if current.database_name not in {placement.database_name, target_database_name}:
                    raise TenantProvisioningError(
                        "placement_changed_during_restore",
                        "Tenant placement changed while restore was running.",
                        retryable=False,
                    )
                current.database_name = target_database_name
                current.placement_version += 1
                current.status = "ready"
        return {**result, "placement_version_incremented": True, "operation_id": str(operation_id)}

    async def move(
        self,
        source_cluster: DatabaseCluster,
        placement: TenantDatabasePlacement,
        *,
        operation_id: UUID,
        target_cluster_id: UUID,
        target_database_name: str,
        target_secret_ref: str,
        target_migration_secret_ref: str,
    ) -> dict[str, object]:
        expected_target_name = f"crystal_move_{operation_id.hex[:16]}"
        if target_database_name != expected_target_name:
            raise TenantProvisioningError(
                "move_target_name_invalid",
                "Move target database name must be derived from its operation ID.",
                retryable=False,
            )
        async with self._core_session_factory() as session:
            target_cluster = await session.get(DatabaseCluster, target_cluster_id)
            if target_cluster is None or not target_cluster.is_active:
                raise TenantProvisioningError(
                    "target_cluster_unavailable",
                    "Target database cluster is missing or inactive.",
                    retryable=False,
                )
        async with self._core_session_factory() as session:
            current = await session.get(TenantDatabasePlacement, placement.id)
            if (
                current is not None
                and current.tenant_id == placement.tenant_id
                and current.cluster_id == target_cluster.id
                and current.database_name == target_database_name
            ):
                await self.validate(target_cluster, current)
                if self._artifact_store is None:
                    raise TenantProvisioningError(
                        "backup_storage_unavailable",
                        "Move backup storage is not configured.",
                        retryable=False,
                    )
                backup_key = self._artifact_store.object_key(
                    str(placement.tenant_id), str(operation_id)
                )
                backup_metadata = await self._artifact_store.head(backup_key)
                if backup_metadata is None:
                    raise TenantProvisioningError(
                        "move_backup_missing",
                        "Completed move has no verifiable source backup artifact.",
                        retryable=False,
                    )
                return {
                    "target_cluster_id": str(target_cluster.id),
                    "target_database_name": target_database_name,
                    "idempotent_cutover": True,
                    "backup_object_key": backup_key,
                    "backup_sha256": backup_metadata["sha256"],
                    "backup_database_instance_id": backup_metadata["database_instance_id"],
                    "backup_operation_id": str(operation_id),
                }
        if target_cluster.id == source_cluster.id:
            raise TenantProvisioningError(
                "move_target_same_cluster",
                "Tenant database move requires a different target cluster.",
                retryable=False,
            )
        await self._enter_maintenance(
            placement,
            expected_cluster_id=source_cluster.id,
            expected_database_name=placement.database_name,
            state="moving",
        )
        await self._drain_tenant_connections(source_cluster, placement.database_name)
        backup = await self.backup(source_cluster, placement, operation_id=operation_id)
        result = await self._restore_artifact(
            target_cluster,
            placement,
            object_key=str(backup["object_key"]),
            expected_sha256=str(backup["sha256"]),
            target_database_name=target_database_name,
            target_migration_secret_ref=target_migration_secret_ref,
            target_runtime_secret_ref=target_secret_ref,
            expected_database_instance_id=str(backup["database_instance_id"]),
        )
        await self._secret_provider.resolve(target_secret_ref)
        async with self._core_session_factory() as session:
            async with session.begin():
                current = await session.scalar(
                    select(TenantDatabasePlacement)
                    .where(TenantDatabasePlacement.id == placement.id)
                    .with_for_update()
                )
                if current is None or current.tenant_id != placement.tenant_id:
                    raise TenantProvisioningError(
                        "placement_not_found",
                        "Tenant placement disappeared during move.",
                        retryable=False,
                    )
                if (
                    current.cluster_id == target_cluster.id
                    and current.database_name == target_database_name
                ):
                    return {
                        **result,
                        "source_cluster_id": str(source_cluster.id),
                        "target_cluster_id": str(target_cluster.id),
                        "idempotent_cutover": True,
                    }
                if (
                    current.cluster_id != source_cluster.id
                    or current.database_name != placement.database_name
                ):
                    raise TenantProvisioningError(
                        "placement_changed_during_move",
                        "Tenant placement changed while move was running.",
                        retryable=False,
                    )
                current.cluster_id = target_cluster.id
                current.database_name = target_database_name
                current.secret_ref = target_secret_ref
                current.migration_secret_ref = target_migration_secret_ref
                current.placement_version += 1
                current.credential_version += 1
                current.status = "ready"
                from app.platform_core.events.schemas import PlacementChanged
                from app.platform_core.events.service import publish_core_event

                await publish_core_event(
                    session,
                    PlacementChanged(
                        tenant_id=current.tenant_id,
                        placement_id=current.id,
                        placement_version=current.placement_version,
                    ),
                    event_key=f"placement-changed:{current.id}:{current.placement_version}",
                    producer="platform.tdm",
                    correlation_id=operation_id,
                )
        return {
            **result,
            "source_cluster_id": str(source_cluster.id),
            "target_cluster_id": str(target_cluster.id),
            "source_database_name": placement.database_name,
            "target_database_name": target_database_name,
            "placement_version_incremented": True,
            "backup_object_key": backup["object_key"],
            "backup_sha256": backup["sha256"],
            "backup_database_instance_id": backup["database_instance_id"],
            "backup_operation_id": str(operation_id),
        }

    async def seed_registration(
        self,
        cluster: DatabaseCluster,
        placement: TenantDatabasePlacement,
        *,
        owner_user_id: UUID,
        schema_ready_product_codes: frozenset[str],
    ) -> dict[str, object]:
        from app.application.identity_access.register_organization import (
            seed_tenant_registration,
        )
        from app.modules.audit.models import AuditLog

        tenant_url = await self._url(cluster, placement.database_name, placement.secret_ref)
        engine = create_async_engine(tenant_url, poolclass=NullPool, pool_pre_ping=True)
        session_factory = async_sessionmaker(engine, expire_on_commit=False)
        try:
            async with session_factory() as session:
                async with session.begin():
                    already_seeded = await session.scalar(
                        select(AuditLog.id)
                        .where(
                            AuditLog.tenant_id == placement.tenant_id,
                            AuditLog.action == "organization.registered",
                        )
                        .limit(1)
                    )
                    if already_seeded is not None:
                        return {"tenant_seeded": True, "idempotent_reuse": True}
                    await seed_tenant_registration(
                        session,
                        placement.tenant_id,
                        owner_user_id,
                        schema_ready_product_codes=schema_ready_product_codes,
                    )
            return {"tenant_seeded": True, "idempotent_reuse": False}
        except Exception:
            raise TenantProvisioningError(
                "tenant_registration_seed_failed",
                "Tenant registration defaults could not be committed.",
            ) from None
        finally:
            await engine.dispose()

    async def deactivate_membership(
        self,
        cluster: DatabaseCluster,
        placement: TenantDatabasePlacement,
        *,
        user_id: UUID,
        actor_id: UUID,
        member_name: str,
    ) -> dict[str, object]:
        from app.modules.identity_access.membership_lifecycle import (
            create_deactivation_notice,
        )

        tenant_url = await self._url(cluster, placement.database_name, placement.secret_ref)
        engine = create_async_engine(tenant_url, poolclass=NullPool, pool_pre_ping=True)
        session_factory = async_sessionmaker(engine, expire_on_commit=False)
        try:
            async with session_factory() as session:
                async with session.begin():
                    notice = await create_deactivation_notice(
                        session,
                        placement.tenant_id,
                        actor_id,
                        user_id,
                        member_name,
                    )
                    assignment_count = await session.scalar(
                        select(func.count())
                        .select_from(MembershipDeactivationAssignment)
                        .where(
                            MembershipDeactivationAssignment.tenant_id == placement.tenant_id,
                            MembershipDeactivationAssignment.notice_id == notice.id,
                        )
                    )
                    result = {
                        "notice_id": str(notice.id),
                        "notice_status": notice.status,
                        "assignment_count": int(assignment_count or 0),
                    }
            return result
        except TenantProvisioningError:
            raise
        except Exception:
            raise TenantProvisioningError(
                "membership_deactivation_tenant_step_failed",
                "Tenant-side membership deactivation processing failed.",
            ) from None
        finally:
            await engine.dispose()

    async def _authorize_decommission(
        self,
        approval_id: UUID,
        operation_id: UUID,
        expected: dict[str, object],
        *,
        begin: bool,
    ) -> str:
        from app.platform_core.database_registry.deletion_governance import (
            DeletionGovernanceError,
            check_execution,
        )

        try:
            async with self._core_session_factory() as session, session.begin():
                approval = await check_execution(session, approval_id, operation_id, begin=begin)
                if any(
                    approval.target_payload.get(key) != value for key, value in expected.items()
                ):
                    raise DeletionGovernanceError(
                        "decommission_target_mismatch",
                        "Физическая цель не соответствует согласованию.",
                    )
                return approval.reference
        except DeletionGovernanceError as exc:
            raise TenantProvisioningError(exc.code, str(exc), retryable=False) from None

    async def decommission(
        self,
        cluster: DatabaseCluster,
        placement: TenantDatabasePlacement,
        *,
        database_name: str,
        approval_id: UUID,
        operation_id: UUID,
        backup_object_key: str,
        backup_sha256: str,
        backup_database_instance_id: str,
        organization_deactivated: bool,
        source_migration_secret_ref: str | None = None,
        source_runtime_secret_ref: str | None = None,
    ) -> dict[str, object]:
        expected: dict[str, object] = {
            "database_name": database_name,
            "database_cluster_id": str(cluster.id),
            "backup_object_key": backup_object_key,
            "backup_sha256": backup_sha256,
            "backup_database_instance_id": backup_database_instance_id,
            "organization_deactivated": organization_deactivated,
            "source_migration_secret_ref": source_migration_secret_ref,
            "source_runtime_secret_ref": source_runtime_secret_ref,
        }
        approval_reference = await self._authorize_decommission(
            approval_id,
            operation_id,
            expected,
            begin=False,
        )
        if self._artifact_store is None:
            raise TenantProvisioningError(
                "decommission_backup_storage_unavailable",
                "Decommission requires a configured backup artifact store.",
                retryable=False,
            )
        backup_metadata = await self._artifact_store.head(backup_object_key)
        if (
            backup_metadata is None
            or backup_metadata["sha256"] != backup_sha256
            or backup_metadata["database_instance_id"] != backup_database_instance_id
            or not backup_metadata["kms_key_id"]
            or backup_metadata["object_lock_mode"] != "GOVERNANCE"
            or backup_metadata["legal_hold_status"] == "ON"
            or not backup_metadata["retention_until"]
        ):
            raise TenantProvisioningError(
                "decommission_backup_not_verified",
                "A verified encrypted backup with Object Lock retention is required before "
                "decommission.",
                retryable=False,
            )
        try:
            retention_until = datetime.fromisoformat(backup_metadata["retention_until"])
        except ValueError:
            raise TenantProvisioningError(
                "decommission_backup_retention_invalid",
                "Backup retention metadata is invalid.",
                retryable=False,
            ) from None
        if retention_until.tzinfo is None or retention_until <= datetime.now(UTC):
            raise TenantProvisioningError(
                "decommission_backup_retention_expired",
                "Backup retention period is not active.",
                retryable=False,
            )
        if not _DATABASE_NAME.fullmatch(database_name):
            raise TenantProvisioningError(
                "invalid_database_name",
                "Database name does not satisfy the platform naming policy.",
                retryable=False,
            )
        await self._authorize_decommission(approval_id, operation_id, expected, begin=False)
        retained_secret_refs: set[str] = set()
        async with self._core_session_factory() as session:
            organization = await session.get(Organization, placement.tenant_id)
            current_placement = await session.get(TenantDatabasePlacement, placement.id)
            if organization is None or current_placement is None:
                raise TenantProvisioningError(
                    "decommission_registry_missing",
                    "Organization or tenant placement is unavailable for decommission.",
                    retryable=False,
                )
            is_current_database = (
                current_placement.cluster_id == cluster.id
                and current_placement.database_name == database_name
            )
            if not is_current_database:
                retained_secret_refs = {
                    current_placement.secret_ref,
                    current_placement.migration_secret_ref,
                }
            if not is_current_database and (
                source_migration_secret_ref is None or source_runtime_secret_ref is None
            ):
                raise TenantProvisioningError(
                    "decommission_source_credentials_missing",
                    "Retired source database decommission requires its original migration and "
                    "runtime secret references.",
                    retryable=False,
                )
            if is_current_database and (
                organization.is_active
                or current_placement.status != "deleting"
                or not organization_deactivated
            ):
                raise TenantProvisioningError(
                    "decommission_current_database_blocked",
                    "Current tenant database can be dropped only after organization deactivation "
                    "and placement retirement.",
                    retryable=False,
                )
            if organization_deactivated and organization.is_active:
                raise TenantProvisioningError(
                    "decommission_organization_state_mismatch",
                    "Decommission approval claims an inactive organization, but Core marks it "
                    "active.",
                    retryable=False,
                )
        migration_ref = source_migration_secret_ref or placement.migration_secret_ref
        runtime_ref = source_runtime_secret_ref or placement.secret_ref
        admin = await self._admin_credentials(cluster)
        admin_url = URL.create(
            "postgresql+asyncpg",
            username=admin.username,
            password=admin.password,
            host=cluster.host,
            port=cluster.port,
            database="postgres",
            query={"ssl": cluster.ssl_mode},
        )
        engine = create_async_engine(admin_url, isolation_level="AUTOCOMMIT", poolclass=NullPool)
        database_instance_id: str | None = None
        database_dropped = False
        roles_dropped = 0
        try:
            async with engine.connect() as connection:
                exists = await connection.scalar(
                    text("SELECT 1 FROM pg_database WHERE datname=:db"), {"db": database_name}
                )
                if exists:
                    expected_migration = await self._secret_provider.resolve(migration_ref)
                    expected_runtime = await self._secret_provider.resolve(runtime_ref)
                    if expected_migration.username == expected_runtime.username:
                        raise TenantProvisioningError(
                            "decommission_role_conflict",
                            "Migration and runtime roles are not distinct.",
                            retryable=False,
                        )
                    owner = await connection.scalar(
                        text("SELECT pg_get_userbyid(datdba) FROM pg_database WHERE datname=:db"),
                        {"db": database_name},
                    )
                    if owner != expected_migration.username:
                        raise TenantProvisioningError(
                            "decommission_owner_mismatch",
                            "Database owner does not match the registered migration role.",
                            retryable=False,
                        )
                    migration_url = await self._url(cluster, database_name, migration_ref)
                    identity = await self._verify_identity(
                        migration_url,
                        tenant_id=placement.tenant_id,
                        placement_id=placement.id,
                    )
                    database_instance_id = identity["database_instance_id"]
                    if database_instance_id != backup_database_instance_id:
                        raise TenantProvisioningError(
                            "decommission_backup_identity_mismatch",
                            "Verified backup does not belong to the database being decommissioned.",
                            retryable=False,
                        )
                    for credentials, purpose in (
                        (expected_migration, "migration"),
                        (expected_runtime, "runtime"),
                    ):
                        role_comment = await connection.scalar(
                            text("SELECT shobj_description(to_regrole(:role)::oid, 'pg_authid')"),
                            {"role": credentials.username},
                        )
                        if role_comment != f"crystal:tenant:{placement.tenant_id}:{purpose}":
                            raise TenantProvisioningError(
                                "decommission_role_identity_mismatch",
                                "Database role ownership marker does not match this tenant.",
                                retryable=False,
                            )
                    # Последняя проверка и постоянная граница начала перед необратимым шагом.
                    await self._authorize_decommission(
                        approval_id, operation_id, expected, begin=True
                    )
                    await connection.execute(
                        text(
                            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                            "WHERE datname=:db AND pid <> pg_backend_pid()"
                        ),
                        {"db": database_name},
                    )
                    quoted_database = connection.dialect.identifier_preparer.quote(database_name)
                    await connection.exec_driver_sql(f"DROP DATABASE {quoted_database}")
                    database_dropped = True
                else:
                    # After a previous successful DROP DATABASE, Vault secrets may already
                    # have been removed. Current registration role names are deterministic.
                    suffix = placement.tenant_id.hex[:16]
                    resolved_roles = []
                    for secret_ref, fallback_name in (
                        (migration_ref, f"crystal_m_{suffix}"),
                        (runtime_ref, f"crystal_r_{suffix}"),
                    ):
                        try:
                            resolved_roles.append(await self._secret_provider.resolve(secret_ref))
                        except RuntimeError:
                            resolved_roles.append(
                                DatabaseCredentials(username=fallback_name, password="")
                            )
                    expected_migration, expected_runtime = resolved_roles
                    if expected_migration.username == expected_runtime.username:
                        raise TenantProvisioningError(
                            "decommission_role_conflict",
                            "Migration and runtime roles are not distinct.",
                            retryable=False,
                        )

                # При повторе база могла быть уже удалена: очистка ролей тоже требует согласования.
                await self._authorize_decommission(approval_id, operation_id, expected, begin=True)
                for credentials, purpose in (
                    (expected_migration, "migration"),
                    (expected_runtime, "runtime"),
                ):
                    role_exists = await connection.scalar(
                        text("SELECT to_regrole(:role) IS NOT NULL"),
                        {"role": credentials.username},
                    )
                    if not role_exists:
                        continue
                    role_comment = await connection.scalar(
                        text("SELECT shobj_description(to_regrole(:role)::oid, 'pg_authid')"),
                        {"role": credentials.username},
                    )
                    expected_comment = f"crystal:tenant:{placement.tenant_id}:{purpose}"
                    if role_comment != expected_comment:
                        raise TenantProvisioningError(
                            "decommission_role_identity_mismatch",
                            "Database role ownership marker does not match this tenant.",
                            retryable=False,
                        )
                    drop_role = await connection.scalar(
                        text("SELECT format('DROP ROLE %I', CAST(:role AS text))"),
                        {"role": credentials.username},
                    )
                    if not isinstance(drop_role, str):
                        raise TenantProvisioningError(
                            "decommission_role_cleanup_failed",
                            "Database role cleanup statement could not be generated.",
                        )
                    await connection.exec_driver_sql(drop_role)
                    roles_dropped += 1
        except TenantProvisioningError:
            raise
        except Exception:
            raise TenantProvisioningError(
                "tenant_database_decommission_failed",
                "Tenant database and its roles could not be safely decommissioned.",
            ) from None
        finally:
            await engine.dispose()

        secrets_deleted = True
        for secret_ref in (runtime_ref, migration_ref):
            if secret_ref in retained_secret_refs:
                continue
            try:
                await self._secret_provider.delete(secret_ref)
            except Exception:
                secrets_deleted = False
        return {
            "database_name": database_name,
            "database_instance_id": database_instance_id,
            "database_dropped": database_dropped,
            "already_absent": not database_dropped,
            "roles_dropped": roles_dropped,
            "secrets_deleted": secrets_deleted,
            "approval_reference": approval_reference,
        }
