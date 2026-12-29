"""Постоянные решения на PostgreSQL; физическое удаление баз не выполняется."""

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, patch
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from app.core.config import get_settings
from app.core.database import get_core_session_factory
from app.core.security import create_access_token
from app.platform_core.database_registry import deletion_governance as service
from app.platform_core.database_registry.deletion_models import (
    TenantDeletionApproval,
)
from app.platform_core.database_registry.lifecycle import TenantDatabaseLifecycleService
from app.platform_core.database_registry.models import (
    DatabaseCluster,
    TenantDatabaseOperation,
    TenantDatabasePlacement,
)
from app.platform_core.database_registry.operations import complete_operation
from app.platform_core.database_registry.provisioner import TenantProvisioningError
from app.platform_core.database_registry.worker import TDMOperation, TenantProvisionOperationHandler
from app.platform_core.identity.models import Membership, Organization, User
from tests.test_product_registry import _owner


@dataclass
class Context:
    tenant_id: UUID
    owner_id: UUID
    approver_id: UUID
    placement_id: UUID
    backup_id: UUID
    headers: dict[str, str]
    approver_headers: dict[str, str]

    @property
    def path(self) -> str:
        return f"/api/v1/platform/tdm/tenants/{self.tenant_id}"


@pytest.fixture
async def context(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> Context:
    headers, tenant_id = await _owner(client)
    async with get_core_session_factory()() as session, session.begin():
        owner_id = await session.scalar(
            select(Membership.user_id).where(
                Membership.tenant_id == tenant_id,
                Membership.role_code == "owner",
            )
        )
        assert owner_id is not None
        organization = await session.get(Organization, tenant_id)
        assert organization is not None
        organization.is_active = False
        approver = User(
            email=uuid4().hex + "@example.com", full_name="Согласующий", password_hash="unused"
        )
        cluster = DatabaseCluster(
            code="gov-" + uuid4().hex[:12],
            host="127.0.0.1",
            port=5434,
            ssl_mode="disable",
            provisioning_secret_ref="never/resolve",
        )
        session.add_all([approver, cluster])
        await session.flush()
        placement = TenantDatabasePlacement(
            tenant_id=tenant_id,
            cluster_id=cluster.id,
            database_name="never_drop_" + uuid4().hex[:12],
            secret_ref="never/runtime",
            migration_secret_ref="never/migration",
            status="ready",
        )
        session.add(placement)
        await session.flush()
        backup = TenantDatabaseOperation(
            tenant_id=tenant_id,
            placement_id=placement.id,
            operation_type="backup",
            status="succeeded",
            idempotency_key="backup-" + uuid4().hex,
            requested_by=owner_id,
            result={
                "object_key": "test/backup",
                "sha256": "a" * 64,
                "database_instance_id": str(uuid4()),
            },
        )
        session.add(backup)
        await session.flush()
        result = Context(
            tenant_id,
            owner_id,
            approver.id,
            placement.id,
            backup.id,
            headers,
            {"Authorization": "Bearer " + create_access_token(approver.id)},
        )
    monkeypatch.setattr(
        get_settings(), "tdm_platform_admin_user_ids", f"{owner_id},{result.approver_id}"
    )
    return result


async def proposal(client: AsyncClient, context: Context) -> UUID:
    response = await client.post(
        context.path + "/deletion-approvals",
        headers={
            **context.headers,
            "Idempotency-Key": str(uuid4()),
        },
        json={
            "reference": "TEST-APPROVAL",
            "reason": "Проверка постоянного согласования",
            "backup_operation_id": str(context.backup_id),
            "retention_not_before": (datetime.now(UTC) - timedelta(days=1)).isoformat(),
        },
    )
    assert response.status_code == 201, response.text
    # В ответ не попадают даже ссылки на секреты.
    assert "secret_ref" not in response.text
    return UUID(response.json()["id"])


async def approved(client: AsyncClient, context: Context) -> UUID:
    identifier = await proposal(client, context)
    response = await client.post(
        context.path + f"/deletion-approvals/{identifier}/decision",
        headers=context.approver_headers,
        json={"decision": "approve", "reason": "Независимая проверка завершена"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["approved_by"] == str(context.approver_id)
    return identifier


async def queued(client: AsyncClient, context: Context) -> tuple[UUID, UUID]:
    identifier = await approved(client, context)
    response = await client.post(
        context.path + "/decommission",
        headers={
            **context.headers,
            "Idempotency-Key": str(uuid4()),
        },
        json={"approval_id": str(identifier)},
    )
    assert response.status_code == 202, response.text
    return identifier, UUID(response.json()["id"])


async def running(operation_id: UUID) -> None:
    async with get_core_session_factory()() as session, session.begin():
        operation = await session.get(TenantDatabaseOperation, operation_id)
        assert operation is not None
        operation.status = "running"
        operation.lease_owner = "governance-test"
        operation.lease_expires_at = datetime.now(UTC) + timedelta(minutes=10)


async def hold(client: AsyncClient, context: Context) -> UUID:
    response = await client.post(
        context.path + "/legal-holds",
        headers={
            **context.headers,
            "Idempotency-Key": str(uuid4()),
        },
        json={"reference": "HOLD-TEST-1", "reason": "Запрет удаления на время проверки"},
    )
    assert response.status_code == 201, response.text
    return UUID(response.json()["id"])


async def test_hold_is_persistent_and_release_keeps_history(
    client: AsyncClient, context: Context
) -> None:
    identifier = await hold(client, context)
    response = await client.get(context.path + "/legal-holds", headers=context.approver_headers)
    assert response.status_code == 200 and response.json()[0]["id"] == str(identifier)
    assert response.json()[0]["released_at"] is None
    response = await client.post(
        context.path + f"/legal-holds/{identifier}/release",
        headers=context.approver_headers,
        json={"reason": "Основание запрета больше не действует"},
    )
    assert response.status_code == 200 and response.json()["released_by"] == str(
        context.approver_id
    )
    response = await client.get(context.path + "/legal-holds", headers=context.headers)
    assert len(response.json()) == 1 and response.json()[0]["release_reason"]


async def test_only_independent_operator_can_approve(client: AsyncClient, context: Context) -> None:
    identifier = await proposal(client, context)
    response = await client.post(
        context.path + f"/deletion-approvals/{identifier}/decision",
        headers=context.headers,
        json={"decision": "approve", "reason": "Попытка согласовать самому"},
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "tdm_dual_control_required"
    # Старые подтверждения и заголовок второго токена не заменяют постоянное решение.
    response = await client.post(
        context.path + "/decommission",
        headers={
            **context.headers,
            "Idempotency-Key": str(uuid4()),
            "X-TDM-Approver-Authorization": context.approver_headers["Authorization"],
        },
        json={
            "backup_operation_id": str(context.backup_id),
            "approval_reference": "old-check",
            "retention_confirmed": True,
            "legal_hold_cleared": True,
        },
    )
    assert response.status_code == 422


async def test_owner_without_operator_role_is_denied(client: AsyncClient, context: Context) -> None:
    headers, _tenant_id = await _owner(client)
    response = await client.get(context.path + "/legal-holds", headers=headers)
    assert response.status_code == 403


async def test_approval_is_bound_once_and_completion_is_atomic(
    client: AsyncClient, context: Context
) -> None:
    identifier = await approved(client, context)
    key = str(uuid4())
    responses = await asyncio.gather(
        *(
            client.post(
                context.path + "/decommission",
                headers={
                    **context.headers,
                    "Idempotency-Key": key,
                },
                json={"approval_id": str(identifier)},
            )
            for _ in range(2)
        )
    )
    assert all(r.status_code == 202 for r in responses)
    assert responses[0].json()["id"] == responses[1].json()["id"]
    operation_id = UUID(responses[0].json()["id"])
    await running(operation_id)
    async with get_core_session_factory()() as session, session.begin():
        record = await service.check_execution(session, identifier, operation_id, begin=True)
        assert record.status == "executing"
    response = await client.post(
        context.path + "/legal-holds",
        headers={
            **context.headers,
            "Idempotency-Key": str(uuid4()),
        },
        json={"reference": "TOO-LATE-HOLD", "reason": "Попытка после начала удаления"},
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "decommission_already_started"
    async with get_core_session_factory()() as session, session.begin():
        assert await complete_operation(
            session, operation_id=operation_id, worker_id="governance-test"
        )
    async with get_core_session_factory()() as session:
        stored_approval = await session.get(TenantDeletionApproval, identifier)
        assert stored_approval is not None and stored_approval.status == "executed"
        assert (
            await session.scalar(
                select(func.count())
                .select_from(TenantDatabaseOperation)
                .where(
                    TenantDatabaseOperation.operation_type == "decommission",
                )
            )
            == 1
        )


@pytest.mark.parametrize(
    "blocker", ["hold", "revoke", "disabled_approver", "changed_placement", "changed_backup"]
)
async def test_worker_rechecks_before_privileged_io(
    client: AsyncClient,
    context: Context,
    blocker: str,
) -> None:
    identifier, operation_id = await queued(client, context)
    if blocker == "hold":
        await hold(client, context)
    elif blocker == "revoke":
        response = await client.post(
            context.path + f"/deletion-approvals/{identifier}/decision",
            headers=context.approver_headers,
            json={"decision": "revoke", "reason": "Согласование отозвано до исполнения"},
        )
        assert response.status_code == 200
    else:
        async with get_core_session_factory()() as session, session.begin():
            if blocker == "disabled_approver":
                user = await session.get(User, context.approver_id)
                assert user is not None
                user.is_active = False
            elif blocker == "changed_placement":
                placement = await session.get(TenantDatabasePlacement, context.placement_id)
                assert placement is not None
                placement.credential_version += 1
            else:
                backup = await session.get(TenantDatabaseOperation, context.backup_id)
                assert backup is not None
                backup.result = {**(backup.result or {}), "sha256": "b" * 64}
    await running(operation_id)
    async with get_core_session_factory()() as session:
        operation = await session.get(TenantDatabaseOperation, operation_id)
        assert operation is not None
        command = TDMOperation(
            operation.id,
            operation.tenant_id,
            operation.placement_id,
            operation.operation_type,
            operation.payload,
        )
    lifecycle = AsyncMock()
    handler = TenantProvisionOperationHandler(
        core_session_factory=get_core_session_factory(),
        provisioner=AsyncMock(),
        lifecycle_service=lifecycle,
    )
    with pytest.raises(TenantProvisioningError):
        await handler.execute(command)
    lifecycle.decommission.assert_not_awaited()


async def test_expired_approval_cannot_enqueue(client: AsyncClient, context: Context) -> None:
    identifier = await approved(client, context)
    with patch("app.platform_core.database_registry.deletion_governance.datetime") as clock:
        clock.now.return_value = datetime.now(UTC) + timedelta(days=2)
        response = await client.post(
            context.path + "/decommission",
            headers={
                **context.headers,
                "Idempotency-Key": str(uuid4()),
            },
            json={"approval_id": str(identifier)},
        )
    assert response.status_code == 409


async def test_hold_wins_race_before_execution(client: AsyncClient, context: Context) -> None:
    identifier, operation_id = await queued(client, context)
    await running(operation_id)
    async with get_core_session_factory()() as first, first.begin():
        await service.create_hold(
            first,
            context.tenant_id,
            context.owner_id,
            identifier=uuid4(),
            reference="RACE-HOLD-1",
            reason="Запрет зарегистрирован раньше удаления",
        )

        async def execute() -> None:
            async with get_core_session_factory()() as second, second.begin():
                await service.check_execution(second, identifier, operation_id, begin=True)

        task = asyncio.create_task(execute())
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(asyncio.shield(task), timeout=0.05)
    with pytest.raises(service.DeletionGovernanceError, match="запрет"):
        await task


async def test_execution_wins_race_and_does_not_accept_late_hold(
    client: AsyncClient, context: Context
) -> None:
    identifier, operation_id = await queued(client, context)
    await running(operation_id)
    async with get_core_session_factory()() as first, first.begin():
        await service.check_execution(first, identifier, operation_id, begin=True)

        async def register() -> None:
            async with get_core_session_factory()() as second, second.begin():
                await service.create_hold(
                    second,
                    context.tenant_id,
                    context.owner_id,
                    identifier=uuid4(),
                    reference="RACE-HOLD-2",
                    reason="Запрет пытаются добавить после начала",
                )

        task = asyncio.create_task(register())
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(asyncio.shield(task), timeout=0.05)
    with pytest.raises(service.DeletionGovernanceError, match="уже начато"):
        await task


async def test_immutable_records_are_protected_by_postgresql(
    client: AsyncClient, context: Context
) -> None:
    identifier = await approved(client, context)
    hold_id = await hold(client, context)
    for sql, record_id in (
        (
            "UPDATE tenant_deletion_approvals SET target_payload='{}'::jsonb WHERE id=:id",
            identifier,
        ),
        ("DELETE FROM tenant_deletion_approvals WHERE id=:id", identifier),
        ("DELETE FROM tenant_legal_holds WHERE id=:id", hold_id),
    ):
        with pytest.raises(IntegrityError):
            async with get_core_session_factory()() as session, session.begin():
                await session.execute(text(sql), {"id": record_id})


async def test_cancel_revokes_bound_approval(client: AsyncClient, context: Context) -> None:
    identifier, operation_id = await queued(client, context)
    response = await client.post(
        f"/api/v1/platform/tdm/operations/{operation_id}/cancel", headers=context.headers
    )
    assert response.status_code == 200
    async with get_core_session_factory()() as session:
        approval = await session.get(TenantDeletionApproval, identifier)
        placement = await session.get(TenantDatabasePlacement, context.placement_id)
        assert approval is not None and approval.status == "revoked"
        assert placement is not None and placement.status == "ready"


async def test_retention_date_blocks_early_execution(client: AsyncClient, context: Context) -> None:
    response = await client.post(
        context.path + "/deletion-approvals",
        headers={
            **context.headers,
            "Idempotency-Key": str(uuid4()),
        },
        json={
            "reference": "RETENTION-TEST",
            "reason": "Подтверждён срок хранения до завтрашнего утра",
            "backup_operation_id": str(context.backup_id),
            "retention_not_before": (datetime.now(UTC) + timedelta(hours=12)).isoformat(),
        },
    )
    assert response.status_code == 201
    identifier = response.json()["id"]
    response = await client.post(
        context.path + f"/deletion-approvals/{identifier}/decision",
        headers=context.approver_headers,
        json={"decision": "approve", "reason": "Срок хранения проверен независимо"},
    )
    assert response.status_code == 200
    response = await client.post(
        context.path + "/decommission",
        headers={
            **context.headers,
            "Idempotency-Key": str(uuid4()),
        },
        json={"approval_id": identifier},
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "deletion_retention_active"


async def test_idempotent_hold_cannot_change_reason(client: AsyncClient, context: Context) -> None:
    headers = {**context.headers, "Idempotency-Key": str(uuid4())}
    body = {"reference": "SAME-HOLD-KEY", "reason": "Первоначальная причина запрета"}
    first = await client.post(context.path + "/legal-holds", headers=headers, json=body)
    second = await client.post(context.path + "/legal-holds", headers=headers, json=body)
    assert first.status_code == second.status_code == 201
    assert first.json()["id"] == second.json()["id"]
    conflict = await client.post(
        context.path + "/legal-holds",
        headers=headers,
        json={**body, "reason": "Другая причина не должна заменить исходную"},
    )
    assert conflict.status_code == 409


async def test_lifecycle_rejects_changed_physical_target_before_artifact_access(
    client: AsyncClient,
    context: Context,
) -> None:
    approval_id, operation_id = await queued(client, context)
    await running(operation_id)
    async with get_core_session_factory()() as session:
        placement = await session.get(TenantDatabasePlacement, context.placement_id)
        assert placement is not None
        cluster = await session.get(DatabaseCluster, placement.cluster_id)
        approval = await session.get(TenantDeletionApproval, approval_id)
        assert cluster is not None and approval is not None
        target = approval.target_payload
    secrets, artifacts = AsyncMock(), AsyncMock()
    lifecycle = TenantDatabaseLifecycleService(
        core_session_factory=get_core_session_factory(),
        secret_provider=secrets,
        artifact_store=artifacts,
    )
    with pytest.raises(TenantProvisioningError) as failure:
        await lifecycle.decommission(
            cluster,
            placement,
            database_name="never_touch_another_database",
            approval_id=approval_id,
            operation_id=operation_id,
            backup_object_key=str(target["backup_object_key"]),
            backup_sha256=str(target["backup_sha256"]),
            backup_database_instance_id=str(target["backup_database_instance_id"]),
            organization_deactivated=True,
        )
    assert failure.value.code == "decommission_target_mismatch"
    secrets.resolve.assert_not_awaited()
    artifacts.head.assert_not_awaited()


async def test_approval_cannot_be_used_for_another_tenant(
    client: AsyncClient, context: Context
) -> None:
    approval_id = await approved(client, context)
    _headers, other_id = await _owner(client)
    response = await client.post(
        f"/api/v1/platform/tdm/tenants/{other_id}/decommission",
        headers={
            **context.headers,
            "Idempotency-Key": str(uuid4()),
        },
        json={"approval_id": str(approval_id)},
    )
    assert response.status_code == 404


async def test_hold_during_artifact_read_stops_before_admin_credentials(
    client: AsyncClient,
    context: Context,
) -> None:
    approval_id, operation_id = await queued(client, context)
    await running(operation_id)
    async with get_core_session_factory()() as session:
        placement = await session.get(TenantDatabasePlacement, context.placement_id)
        assert placement is not None
        cluster = await session.get(DatabaseCluster, placement.cluster_id)
        approval = await session.get(TenantDeletionApproval, approval_id)
        assert cluster is not None and approval is not None
        target = approval.target_payload

    async def read_artifact(_key: str) -> dict[str, str]:
        await hold(client, context)
        return {
            "sha256": str(target["backup_sha256"]),
            "database_instance_id": str(target["backup_database_instance_id"]),
            "kms_key_id": "test-key",
            "object_lock_mode": "GOVERNANCE",
            "legal_hold_status": "OFF",
            "retention_until": (datetime.now(UTC) + timedelta(days=1)).isoformat(),
        }

    secrets, artifacts = AsyncMock(), AsyncMock()
    artifacts.head.side_effect = read_artifact
    lifecycle = TenantDatabaseLifecycleService(
        core_session_factory=get_core_session_factory(),
        secret_provider=secrets,
        artifact_store=artifacts,
    )
    with pytest.raises(TenantProvisioningError) as failure:
        await lifecycle.decommission(
            cluster,
            placement,
            database_name=str(target["database_name"]),
            approval_id=approval_id,
            operation_id=operation_id,
            backup_object_key=str(target["backup_object_key"]),
            backup_sha256=str(target["backup_sha256"]),
            backup_database_instance_id=str(target["backup_database_instance_id"]),
            organization_deactivated=True,
        )
    assert failure.value.code == "tenant_legal_hold"
    secrets.resolve.assert_not_awaited()


async def test_started_deletion_can_retry_but_cannot_be_cancelled(
    client: AsyncClient,
    context: Context,
) -> None:
    approval_id, operation_id = await queued(client, context)
    await running(operation_id)
    async with get_core_session_factory()() as session, session.begin():
        await service.check_execution(session, approval_id, operation_id, begin=True)
    async with get_core_session_factory()() as session, session.begin():
        operation = await session.get(TenantDatabaseOperation, operation_id)
        assert operation is not None
        operation.status = "failed"
        operation.lease_owner = operation.lease_expires_at = None
    base = f"/api/v1/platform/tdm/operations/{operation_id}"
    retried = await client.post(base + "/retry", headers=context.headers)
    assert retried.status_code == 200 and retried.json()["status"] == "queued"
    cancelled = await client.post(base + "/cancel", headers=context.headers)
    assert cancelled.status_code == 409
    assert cancelled.json()["error"]["code"] == "decommission_already_started"
