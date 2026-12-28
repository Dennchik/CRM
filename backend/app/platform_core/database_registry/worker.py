from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.platform_core.database_registry.lifecycle import TenantDatabaseLifecycleService
from app.platform_core.database_registry.models import (
    DatabaseCluster,
    TenantDatabaseOperation,
    TenantDatabasePlacement,
)
from app.platform_core.database_registry.operations import (
    claim_due_operations,
    complete_operation,
    fail_operation,
    heartbeat_operation,
)
from app.platform_core.database_registry.provisioner import (
    TenantDatabaseProvisioner,
    TenantProvisioningError,
)
from app.platform_core.database_registry.registration import provision_registration
from app.platform_core.identity.models import Organization

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class TDMOperation:
    id: UUID
    tenant_id: UUID
    placement_id: UUID
    operation_type: str
    payload: dict[str, object]


class TDMOperationHandler(Protocol):
    async def execute(self, operation: TDMOperation) -> dict[str, object]: ...

    async def on_terminal_failure(self, operation: TDMOperation, error: Exception) -> None: ...


class TenantProvisionOperationHandler:
    def __init__(
        self,
        *,
        core_session_factory: async_sessionmaker[AsyncSession],
        provisioner: TenantDatabaseProvisioner,
        lifecycle_service: TenantDatabaseLifecycleService,
    ) -> None:
        self._core_session_factory = core_session_factory
        self._provisioner = provisioner
        self._lifecycle_service = lifecycle_service

    async def execute(self, operation: TDMOperation) -> dict[str, object]:
        supported_operations = {
            "provision",
            "migrate",
            "validate",
            "backup",
            "restore",
            "move",
            "decommission",
            "deactivate_membership",
        }
        if operation.operation_type not in supported_operations:
            raise TenantProvisioningError(
                "unsupported_operation",
                "This worker release does not support the requested operation type.",
                retryable=False,
            )

        async with self._core_session_factory() as session:
            placement = await session.get(TenantDatabasePlacement, operation.placement_id)
            if placement is None or placement.tenant_id != operation.tenant_id:
                raise TenantProvisioningError(
                    "placement_not_found",
                    "Tenant database placement does not exist for this operation.",
                    retryable=False,
                )
            allowed_states = {
                "provision": {"provisioning", "ready"},
                "migrate": {"ready"},
                "validate": {"ready"},
                "backup": {"ready"},
                "restore": {"ready", "restoring"},
                "move": {"ready", "moving"},
                "decommission": {"ready", "deleting", "failed"},
                "deactivate_membership": {"ready"},
            }[operation.operation_type]
            if placement.status not in allowed_states:
                raise TenantProvisioningError(
                    "placement_state_conflict",
                    "Tenant database placement is not in a state allowed for this operation.",
                    retryable=False,
                )
            cluster = await session.get(DatabaseCluster, placement.cluster_id)
            if cluster is None or (
                not cluster.is_active and operation.operation_type != "decommission"
            ):
                raise TenantProvisioningError(
                    "cluster_unavailable",
                    "Tenant database cluster is missing or inactive.",
                )

        if operation.operation_type == "provision":
            registration = operation.payload.get("registration")
            if registration is not None:
                if not isinstance(registration, dict):
                    raise TenantProvisioningError(
                        "registration_payload_invalid",
                        "Registration provisioning payload is invalid.",
                        retryable=False,
                    )
                owner_user_raw = registration.get("owner_user_id")
                if not isinstance(owner_user_raw, str):
                    raise TenantProvisioningError(
                        "registration_payload_invalid",
                        "Registration owner identifier is missing.",
                        retryable=False,
                    )
                try:
                    owner_user_id = UUID(owner_user_raw)
                except ValueError:
                    raise TenantProvisioningError(
                        "registration_payload_invalid",
                        "Registration owner identifier is invalid.",
                        retryable=False,
                    ) from None
                return await provision_registration(
                    self._provisioner,
                    self._lifecycle_service,
                    cluster,
                    placement,
                    owner_user_id=owner_user_id,
                )
            result = await self._provisioner.provision(cluster, placement)
            return {
                "database_created": result.database_created,
                "schema_revision": result.schema_revision,
            }

        if operation.operation_type != "migrate":
            return await self._execute_lifecycle(operation, cluster, placement)

        payload = operation.payload
        required_strings = (
            "product_code",
            "revision_id",
            "branch_label",
            "schema_version",
            "manifest_version",
            "manifest_digest",
            "target_status",
            "actor_id",
        )
        if any(
            not isinstance(payload.get(key), str) or not payload[key] for key in required_strings
        ):
            raise TenantProvisioningError(
                "product_migration_payload_invalid",
                "Product migration operation payload is incomplete.",
                retryable=False,
            )
        is_new_install = payload.get("is_new_install")
        if not isinstance(is_new_install, bool):
            raise TenantProvisioningError(
                "product_migration_payload_invalid",
                "Product migration operation does not declare its installation mode.",
                retryable=False,
            )
        try:
            actor_id = UUID(str(payload["actor_id"]))
        except ValueError:
            raise TenantProvisioningError(
                "product_migration_payload_invalid",
                "Product migration actor identifier is invalid.",
                retryable=False,
            ) from None
        return await self._provisioner.migrate_product(
            cluster,
            placement,
            product_code=str(payload["product_code"]),
            revision_id=str(payload["revision_id"]),
            branch_label=str(payload["branch_label"]),
            schema_version=str(payload["schema_version"]),
            manifest_version=str(payload["manifest_version"]),
            manifest_digest=str(payload["manifest_digest"]),
            target_status=str(payload["target_status"]),
            actor_id=actor_id,
            operation_id=operation.id,
            is_new_install=is_new_install,
        )

    async def _execute_lifecycle(
        self,
        operation: TDMOperation,
        cluster: DatabaseCluster,
        placement: TenantDatabasePlacement,
    ) -> dict[str, object]:
        payload = operation.payload
        if operation.operation_type == "validate":
            return await self._lifecycle_service.validate(cluster, placement)
        if operation.operation_type == "backup":
            return await self._lifecycle_service.backup(
                cluster, placement, operation_id=operation.id
            )
        if operation.operation_type == "restore":
            backup_id_raw = payload.get("backup_operation_id")
            target_name = payload.get("target_database_name")
            if not isinstance(backup_id_raw, str) or not isinstance(target_name, str):
                raise TenantProvisioningError(
                    "restore_payload_invalid",
                    "Restore operation must reference a completed backup and a target database "
                    "name.",
                    retryable=False,
                )
            try:
                backup_id = UUID(backup_id_raw)
            except ValueError:
                raise TenantProvisioningError(
                    "restore_payload_invalid",
                    "Backup operation identifier is invalid.",
                    retryable=False,
                ) from None
            async with self._core_session_factory() as session:
                backup_operation = await session.get(TenantDatabaseOperation, backup_id)
                if (
                    backup_operation is None
                    or backup_operation.tenant_id != operation.tenant_id
                    or backup_operation.placement_id != operation.placement_id
                    or backup_operation.operation_type != "backup"
                    or backup_operation.status != "succeeded"
                    or not isinstance(backup_operation.result, dict)
                ):
                    raise TenantProvisioningError(
                        "restore_backup_not_found",
                        "Restore requires a successful backup for the same tenant placement.",
                        retryable=False,
                    )
                artifact = dict(backup_operation.result)
            object_key = artifact.get("object_key")
            sha256 = artifact.get("sha256")
            database_instance_id = artifact.get("database_instance_id")
            if (
                not isinstance(object_key, str)
                or not isinstance(sha256, str)
                or not isinstance(database_instance_id, str)
            ):
                raise TenantProvisioningError(
                    "restore_backup_metadata_invalid",
                    "Completed backup does not contain valid artifact metadata.",
                    retryable=False,
                )
            return await self._lifecycle_service.restore(
                cluster,
                placement,
                object_key=object_key,
                sha256=sha256,
                database_instance_id=database_instance_id,
                target_database_name=target_name,
                operation_id=operation.id,
            )
        if operation.operation_type == "move":
            target_cluster_raw = payload.get("target_cluster_id")
            target_name = payload.get("target_database_name")
            target_secret_ref = payload.get("target_secret_ref")
            target_migration_ref = payload.get("target_migration_secret_ref")
            if (
                not isinstance(target_cluster_raw, str)
                or not target_cluster_raw
                or not isinstance(target_name, str)
                or not target_name
                or not isinstance(target_secret_ref, str)
                or not target_secret_ref
                or not isinstance(target_migration_ref, str)
                or not target_migration_ref
            ):
                raise TenantProvisioningError(
                    "move_payload_invalid",
                    "Move operation does not contain a complete target placement.",
                    retryable=False,
                )
            try:
                target_cluster_id = UUID(target_cluster_raw)
            except ValueError:
                raise TenantProvisioningError(
                    "move_payload_invalid",
                    "Target cluster identifier is invalid.",
                    retryable=False,
                ) from None
            return await self._lifecycle_service.move(
                cluster,
                placement,
                operation_id=operation.id,
                target_cluster_id=target_cluster_id,
                target_database_name=target_name,
                target_secret_ref=target_secret_ref,
                target_migration_secret_ref=target_migration_ref,
            )
        if operation.operation_type == "deactivate_membership":
            member_user_raw = payload.get("member_user_id")
            actor_raw = payload.get("actor_id")
            member_name = payload.get("member_name")
            if (
                not isinstance(member_user_raw, str)
                or not isinstance(actor_raw, str)
                or not isinstance(member_name, str)
            ):
                raise TenantProvisioningError(
                    "membership_deactivation_payload_invalid",
                    "Membership deactivation operation payload is incomplete.",
                    retryable=False,
                )
            try:
                member_user_id = UUID(member_user_raw)
                actor_id = UUID(actor_raw)
            except ValueError:
                raise TenantProvisioningError(
                    "membership_deactivation_payload_invalid",
                    "Membership deactivation identifiers are invalid.",
                    retryable=False,
                ) from None
            return await self._lifecycle_service.deactivate_membership(
                cluster,
                placement,
                user_id=member_user_id,
                actor_id=actor_id,
                member_name=member_name,
            )
        if operation.operation_type == "decommission":
            database_name = payload.get("database_name")
            approval_reference = payload.get("approval_reference")
            source_migration_ref = payload.get("source_migration_secret_ref")
            source_runtime_ref = payload.get("source_runtime_secret_ref")
            source_cluster_raw = payload.get("database_cluster_id")
            decommission_cluster = cluster
            if source_cluster_raw is not None:
                if not isinstance(source_cluster_raw, str):
                    raise TenantProvisioningError(
                        "decommission_payload_invalid",
                        "Source database cluster identifier is invalid.",
                        retryable=False,
                    )
                try:
                    source_cluster_id = UUID(source_cluster_raw)
                except ValueError:
                    raise TenantProvisioningError(
                        "decommission_payload_invalid",
                        "Source database cluster identifier is invalid.",
                        retryable=False,
                    ) from None
                async with self._core_session_factory() as session:
                    source_cluster = await session.get(DatabaseCluster, source_cluster_id)
                if source_cluster is None:
                    raise TenantProvisioningError(
                        "decommission_cluster_not_found",
                        "Source database cluster is missing from the registry.",
                        retryable=False,
                    )
                decommission_cluster = source_cluster
            backup_operation_raw = payload.get("backup_operation_id")
            retention_confirmed = payload.get("retention_confirmed")
            legal_hold_cleared = payload.get("legal_hold_cleared")
            organization_deactivated = payload.get("organization_deactivated")
            if (
                not isinstance(database_name, str)
                or not isinstance(approval_reference, str)
                or not isinstance(backup_operation_raw, str)
                or not isinstance(retention_confirmed, bool)
                or not isinstance(legal_hold_cleared, bool)
                or not isinstance(organization_deactivated, bool)
                or (source_migration_ref is not None and not isinstance(source_migration_ref, str))
                or (source_runtime_ref is not None and not isinstance(source_runtime_ref, str))
            ):
                raise TenantProvisioningError(
                    "decommission_payload_invalid",
                    "Decommission operation does not contain complete approval metadata.",
                    retryable=False,
                )
            try:
                backup_operation_id = UUID(backup_operation_raw)
            except ValueError:
                raise TenantProvisioningError(
                    "decommission_backup_reference_invalid",
                    "Backup operation identifier is invalid.",
                    retryable=False,
                ) from None
            async with self._core_session_factory() as session:
                backup_operation = await session.get(TenantDatabaseOperation, backup_operation_id)
                if (
                    backup_operation is None
                    or backup_operation.tenant_id != operation.tenant_id
                    or backup_operation.placement_id != operation.placement_id
                    or backup_operation.status != "succeeded"
                    or backup_operation.operation_type not in {"backup", "move"}
                    or not isinstance(backup_operation.result, dict)
                ):
                    raise TenantProvisioningError(
                        "decommission_backup_not_found",
                        "Decommission requires a successful backup or move operation for this "
                        "placement.",
                        retryable=False,
                    )
                backup_result = dict(backup_operation.result)
            if backup_operation.operation_type == "backup":
                backup_object_key = backup_result.get("object_key")
                backup_sha256 = backup_result.get("sha256")
                backup_database_instance_id = backup_result.get("database_instance_id")
            else:
                backup_object_key = backup_result.get("backup_object_key")
                backup_sha256 = backup_result.get("backup_sha256")
                backup_database_instance_id = backup_result.get("backup_database_instance_id")
            if (
                not isinstance(backup_object_key, str)
                or not isinstance(backup_sha256, str)
                or not isinstance(backup_database_instance_id, str)
            ):
                raise TenantProvisioningError(
                    "decommission_backup_metadata_invalid",
                    "Referenced operation does not contain a complete backup artifact.",
                    retryable=False,
                )
            return await self._lifecycle_service.decommission(
                decommission_cluster,
                placement,
                database_name=database_name,
                approval_reference=approval_reference,
                backup_object_key=backup_object_key,
                backup_sha256=backup_sha256,
                backup_database_instance_id=backup_database_instance_id,
                retention_confirmed=retention_confirmed,
                legal_hold_cleared=legal_hold_cleared,
                organization_deactivated=organization_deactivated,
                source_migration_secret_ref=source_migration_ref,
                source_runtime_secret_ref=source_runtime_ref,
            )
        raise TenantProvisioningError(
            "unsupported_operation",
            "This worker release does not support the requested operation type.",
            retryable=False,
        )

    async def on_terminal_failure(self, operation: TDMOperation, error: Exception) -> None:
        if operation.operation_type in {"move", "restore"}:
            async with self._core_session_factory() as session:
                placement = await session.get(TenantDatabasePlacement, operation.placement_id)
                if placement is None or placement.tenant_id != operation.tenant_id:
                    return
                cluster = await session.get(DatabaseCluster, placement.cluster_id)
            if cluster is not None:
                await self._lifecycle_service.release_maintenance_if_source_valid(
                    cluster, placement.id
                )
            return
        if operation.operation_type != "migrate":
            return
        payload = operation.payload
        product_code = payload.get("product_code")
        actor_raw = payload.get("actor_id")
        previous_status = payload.get("previous_status")
        is_new_install = payload.get("is_new_install")
        if not isinstance(product_code, str) or not isinstance(actor_raw, str):
            return
        if not isinstance(is_new_install, bool):
            return
        try:
            actor_id = UUID(actor_raw)
        except ValueError:
            return
        async with self._core_session_factory() as session:
            placement = await session.get(TenantDatabasePlacement, operation.placement_id)
            if placement is None or placement.tenant_id != operation.tenant_id:
                return
            cluster = await session.get(DatabaseCluster, placement.cluster_id)
            if cluster is None:
                return
        await self._provisioner.rollback_product_installation(
            cluster,
            placement,
            product_code=product_code,
            actor_id=actor_id,
            previous_status=previous_status if isinstance(previous_status, str) else None,
            is_new_install=is_new_install,
        )


async def _heartbeat_loop(
    stop_event: asyncio.Event,
    session_factory: async_sessionmaker[AsyncSession],
    *,
    operation_id: UUID,
    worker_id: str,
    lease_seconds: int,
    interval_seconds: int = 30,
) -> None:
    while not stop_event.is_set():
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval_seconds)
            return
        except TimeoutError:
            pass
        async with session_factory() as session:
            async with session.begin():
                renewed = await heartbeat_operation(
                    session,
                    operation_id=operation_id,
                    worker_id=worker_id,
                    lease_seconds=lease_seconds,
                )
        if not renewed:
            return


async def _process_operation(
    session_factory: async_sessionmaker[AsyncSession],
    handler: TDMOperationHandler,
    operation: TDMOperation,
    *,
    worker_id: str,
    lease_seconds: int,
    retry_base_seconds: int,
    retry_max_seconds: int,
) -> None:
    heartbeat_stop = asyncio.Event()
    heartbeat_task = asyncio.create_task(
        _heartbeat_loop(
            heartbeat_stop,
            session_factory,
            operation_id=operation.id,
            worker_id=worker_id,
            lease_seconds=lease_seconds,
        )
    )
    try:
        result = await handler.execute(operation)
    except TenantProvisioningError as exc:
        async with session_factory() as session:
            async with session.begin():
                state = await fail_operation(
                    session,
                    operation_id=operation.id,
                    worker_id=worker_id,
                    error_code=exc.code,
                    safe_message=str(exc),
                    retry_base_seconds=retry_base_seconds,
                    retry_max_seconds=retry_max_seconds,
                    retryable=exc.retryable,
                )
                if state == "failed":
                    placement = await session.scalar(
                        select(TenantDatabasePlacement)
                        .where(TenantDatabasePlacement.id == operation.placement_id)
                        .with_for_update()
                    )
                    if placement is not None and placement.status == "provisioning":
                        placement.status = "failed"
        if state == "failed":
            try:
                await handler.on_terminal_failure(operation, exc)
            except Exception as rollback_error:
                logger.error(
                    "tdm.operation_compensation_failed operation_id=%s error_type=%s",
                    operation.id,
                    type(rollback_error).__name__,
                )
        logger.warning(
            "tdm.operation_failed operation_id=%s error_code=%s state=%s",
            operation.id,
            exc.code,
            state,
        )
    except Exception as exc:
        async with session_factory() as session:
            async with session.begin():
                state = await fail_operation(
                    session,
                    operation_id=operation.id,
                    worker_id=worker_id,
                    error_code="unexpected_provisioning_error",
                    safe_message="Tenant provisioning failed unexpectedly.",
                    retry_base_seconds=retry_base_seconds,
                    retry_max_seconds=retry_max_seconds,
                )
        if state == "failed":
            try:
                await handler.on_terminal_failure(operation, exc)
            except Exception as rollback_error:
                logger.error(
                    "tdm.operation_compensation_failed operation_id=%s error_type=%s",
                    operation.id,
                    type(rollback_error).__name__,
                )
        logger.error(
            "tdm.operation_failed operation_id=%s error_type=%s state=%s",
            operation.id,
            type(exc).__name__,
            state,
        )
    else:
        async with session_factory() as session:
            async with session.begin():
                completed = await complete_operation(
                    session,
                    operation_id=operation.id,
                    worker_id=worker_id,
                    result=result,
                )
                if completed:
                    placement = await session.scalar(
                        select(TenantDatabasePlacement)
                        .where(TenantDatabasePlacement.id == operation.placement_id)
                        .with_for_update()
                    )
                    if placement is not None and placement.status == "provisioning":
                        placement.status = "ready"
                        placement.ready_at = datetime.now(UTC)
                    if (
                        operation.operation_type == "provision"
                        and "registration" in operation.payload
                    ):
                        organization = await session.scalar(
                            select(Organization)
                            .where(Organization.id == operation.tenant_id)
                            .with_for_update()
                        )
                        if organization is None:
                            raise RuntimeError(
                                "Registration organization disappeared before provisioning "
                                "completed."
                            )
                        organization.is_active = True
        if completed:
            logger.info(
                "tdm.operation_succeeded operation_id=%s tenant_id=%s",
                operation.id,
                operation.tenant_id,
            )
    finally:
        heartbeat_stop.set()
        await asyncio.gather(heartbeat_task, return_exceptions=True)


async def run_tdm_worker_cycle(
    session_factory: async_sessionmaker[AsyncSession],
    handler: TDMOperationHandler,
    *,
    worker_id: str,
    batch_size: int = 2,
    lease_seconds: int = 1800,
    retry_base_seconds: int = 10,
    retry_max_seconds: int = 3600,
) -> int:
    async with session_factory() as session:
        async with session.begin():
            claimed = await claim_due_operations(
                session,
                worker_id=worker_id,
                batch_size=batch_size,
                lease_seconds=lease_seconds,
                operation_types={
                    "provision",
                    "migrate",
                    "validate",
                    "backup",
                    "restore",
                    "move",
                    "decommission",
                    "deactivate_membership",
                },
            )
            operations = [
                TDMOperation(
                    id=item.id,
                    tenant_id=item.tenant_id,
                    placement_id=item.placement_id,
                    operation_type=item.operation_type,
                    payload=dict(item.payload),
                )
                for item in claimed
            ]

    if operations:
        await asyncio.gather(
            *(
                _process_operation(
                    session_factory,
                    handler,
                    operation,
                    worker_id=worker_id,
                    lease_seconds=lease_seconds,
                    retry_base_seconds=retry_base_seconds,
                    retry_max_seconds=retry_max_seconds,
                )
                for operation in operations
            )
        )
    return len(operations)


async def run_tdm_worker(
    stop_event: asyncio.Event,
    session_factory: async_sessionmaker[AsyncSession],
    handler: TDMOperationHandler,
    *,
    poll_interval_seconds: float = 2.0,
    batch_size: int = 2,
    lease_seconds: int = 1800,
    retry_base_seconds: int = 10,
    retry_max_seconds: int = 3600,
) -> None:
    worker_id = f"crystal-tdm-{uuid4()}"
    logger.info("tdm.worker_started worker_id=%s", worker_id)
    try:
        while not stop_event.is_set():
            try:
                processed = await run_tdm_worker_cycle(
                    session_factory,
                    handler,
                    worker_id=worker_id,
                    batch_size=batch_size,
                    lease_seconds=lease_seconds,
                    retry_base_seconds=retry_base_seconds,
                    retry_max_seconds=retry_max_seconds,
                )
                if processed == 0:
                    try:
                        await asyncio.wait_for(stop_event.wait(), timeout=poll_interval_seconds)
                    except TimeoutError:
                        continue
            except Exception as exc:
                logger.error(
                    "tdm.worker_cycle_failed worker_id=%s error_type=%s",
                    worker_id,
                    type(exc).__name__,
                )
                try:
                    await asyncio.wait_for(stop_event.wait(), timeout=poll_interval_seconds)
                except TimeoutError:
                    continue
    finally:
        logger.info("tdm.worker_stopped worker_id=%s", worker_id)
