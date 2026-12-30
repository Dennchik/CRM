"""Границы организаций без подключения к базам и применения миграций."""

import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from sqlalchemy.engine import URL
from starlette.requests import Request

from app.api.v1 import deps
from app.core.tenant import TenantContext
from app.modules.events import service as event_service
from app.modules.events import tenant_worker
from app.modules.events.models import EventDelivery, OutboxEvent
from app.platform_core.database_registry.models import (
    DatabaseCluster,
    TenantDatabaseOperation,
    TenantDatabasePlacement,
)
from app.platform_core.database_registry.pool import TenantEnginePoolManager
from app.platform_core.database_registry.provisioner import TenantProvisioningError
from app.platform_core.database_registry.worker import TDMOperation, TenantProvisionOperationHandler
from app.platform_core.events.models import CoreOutboxEvent
from app.platform_core.events.schemas import ProvisionRequested
from app.platform_core.events.service import CoreEventConflict, validate_payload
from app.platform_core.identity.errors import TenantAccessDeniedError


def session_factory_for(session):
    context = AsyncMock()
    context.__aenter__.return_value = session
    return Mock(return_value=context)


def placement():
    return TenantDatabasePlacement(
        id=uuid4(),
        tenant_id=uuid4(),
        cluster_id=uuid4(),
        database_name="never_connected",
        status="ready",
        placement_version=1,
        credential_version=1,
    )


@pytest.mark.parametrize(
    "operation_type",
    [
        "provision",
        "migrate",
        "validate",
        "backup",
        "restore",
        "move",
        "decommission",
        "deactivate_membership",
    ],
)
async def test_foreign_placement_is_rejected_before_privileged_io(operation_type):
    target = placement()
    session = AsyncMock()
    session.get.return_value = target
    provisioner, lifecycle = AsyncMock(), AsyncMock()
    handler = TenantProvisionOperationHandler(
        core_session_factory=session_factory_for(session),
        provisioner=provisioner,
        lifecycle_service=lifecycle,
    )
    operation = TDMOperation(uuid4(), uuid4(), target.id, operation_type, {})

    with pytest.raises(TenantProvisioningError) as error:
        await handler.execute(operation)

    assert error.value.code == "placement_not_found"
    assert len(session.get.await_args_list) == 1
    assert not provisioner.mock_calls
    assert not lifecycle.mock_calls


@pytest.mark.parametrize("foreign_field", ["tenant_id", "placement_id"])
async def test_restore_cannot_use_another_organization_or_placement_backup(foreign_field):
    target = placement()
    cluster = DatabaseCluster(id=target.cluster_id, is_active=True)
    backup = TenantDatabaseOperation(
        id=uuid4(),
        tenant_id=target.tenant_id,
        placement_id=target.id,
        operation_type="backup",
        status="succeeded",
        result={},
    )
    setattr(backup, foreign_field, uuid4())
    session = AsyncMock()
    session.get.side_effect = [target, cluster, backup]
    lifecycle = AsyncMock()
    handler = TenantProvisionOperationHandler(
        core_session_factory=session_factory_for(session),
        provisioner=AsyncMock(),
        lifecycle_service=lifecycle,
    )
    operation = TDMOperation(
        uuid4(),
        target.tenant_id,
        target.id,
        "restore",
        {"backup_operation_id": str(backup.id), "target_database_name": "never_restored"},
    )

    with pytest.raises(TenantProvisioningError) as error:
        await handler.execute(operation)

    assert error.value.code == "restore_backup_not_found"
    assert not lifecycle.mock_calls


async def test_invalidating_one_organization_preserves_another_pool():
    manager = TenantEnginePoolManager()
    first, second = placement(), placement()
    url = URL.create("postgresql+asyncpg", database="never_connected")

    async def factory(target):
        return await manager.get_session_factory(
            context=TenantContext(target.tenant_id, uuid4(), "owner"),
            placement=target,
            database_url=url,
        )

    try:
        first_factory, second_factory = await factory(first), await factory(second)
        assert await manager.invalidate_tenant(first.tenant_id) == 1
        assert await factory(second) is second_factory
        assert await factory(first) is not first_factory
    finally:
        await manager.dispose()


async def test_failed_tenant_does_not_prevent_healthy_tenant_event_processing(monkeypatch):
    failed_id, healthy_id = uuid4(), uuid4()
    stop = asyncio.Event()
    session = AsyncMock()
    session.scalars.return_value = SimpleNamespace(all=lambda: [failed_id, healthy_id])
    healthy_session = AsyncMock()
    healthy_session.begin = Mock(return_value=AsyncMock())
    healthy_factory = session_factory_for(healthy_session)

    async def resolve(tenant_id):
        if tenant_id == failed_id:
            raise ConnectionError("Недоступна одна база")
        return healthy_factory

    resolver = SimpleNamespace(get_background_session_factory=AsyncMock(side_effect=resolve))

    async def process(factory, **kwargs):
        assert factory is healthy_factory
        stop.set()

    cycle = AsyncMock(side_effect=process)
    monkeypatch.setattr(tenant_worker, "run_worker_cycle", cycle)
    purge = AsyncMock()
    monkeypatch.setattr(tenant_worker, "purge_configured_relationship_data", purge)
    settings = SimpleNamespace(
        tenant_db_max_cached_engines=2,
        relationship_retention_interval_seconds=60,
        event_worker_poll_interval_seconds=0.01,
    )
    await asyncio.wait_for(
        tenant_worker.run_tenant_worker(stop, session_factory_for(session), resolver, settings),
        timeout=1,
    )
    cycle.assert_awaited_once()
    purge.assert_awaited_once_with(healthy_session)
    assert resolver.get_background_session_factory.await_count == 2


async def test_same_user_keeps_independent_organization_roles(monkeypatch):
    user = SimpleNamespace(id=uuid4(), full_name="Пользователь")
    first_id, second_id = uuid4(), uuid4()
    lookup = AsyncMock(
        side_effect=[
            SimpleNamespace(tenant_id=first_id, role_code="owner"),
            SimpleNamespace(tenant_id=second_id, role_code="member"),
            None,
        ]
    )
    monkeypatch.setattr(deps.identity_service, "get_active_membership", lookup)
    factory = session_factory_for(AsyncMock())
    monkeypatch.setattr(deps, "get_core_session_factory", lambda: factory)
    request = Request({"type": "http"})

    first = await deps.get_core_verified_tenant_context(request, user, first_id)
    second = await deps.get_core_verified_tenant_context(request, user, second_id)
    assert (first.tenant_id, first.role_code) == (first_id, "owner")
    assert (second.tenant_id, second.role_code) == (second_id, "member")
    with pytest.raises(TenantAccessDeniedError):
        await deps.get_core_verified_tenant_context(request, user, uuid4())
    assert [call.args[1] for call in lookup.await_args_list] == [user.id] * 3


@pytest.mark.parametrize("corruption", ["tenant", "version", "extra_field"])
def test_core_event_rejects_foreign_tenant_and_unknown_contract(corruption):
    from pydantic import ValidationError

    tenant_id = uuid4()
    payload = ProvisionRequested(
        tenant_id=tenant_id,
        placement_id=uuid4(),
        owner_user_id=uuid4(),
    ).model_dump(mode="json")
    event = CoreOutboxEvent(
        tenant_id=tenant_id,
        event_type=ProvisionRequested.event_type,
        schema_version=1,
        payload=payload,
    )
    if corruption == "tenant":
        event.tenant_id = uuid4()
    elif corruption == "version":
        event.schema_version = 2
    else:
        event.payload["group_id"] = str(uuid4())
    with pytest.raises((CoreEventConflict, ValidationError)):
        validate_payload(event)


async def test_inbox_duplicate_does_not_repeat_business_handler(monkeypatch):
    delivery = EventDelivery(
        id=uuid4(),
        event_id=uuid4(),
        consumer_code="test.consumer",
        status="processing",
        locked_by="worker",
        attempts=2,
        replay_count=0,
        locked_at=datetime.now(UTC),
    )
    event = OutboxEvent(
        id=delivery.event_id,
        tenant_id=uuid4(),
        event_type="tasks.task.completed",
        schema_version=1,
        producer="tasks",
        occurred_at=datetime.now(UTC),
        payload={},
    )
    session = AsyncMock()
    session.begin = Mock(return_value=AsyncMock())
    session.add = Mock()
    session.scalar.side_effect = [delivery, None]
    session.get.return_value = event
    consumer = SimpleNamespace(
        consumer_code="test.consumer",
        event_types={event.event_type},
        handler=AsyncMock(),
    )
    monkeypatch.setattr(event_service, "get_consumer", lambda code: consumer)

    result = await event_service.process_delivery(
        session_factory_for(session),
        delivery_id=delivery.id,
        worker_id="worker",
        max_attempts=3,
        retry_base_seconds=1,
        retry_max_seconds=10,
    )
    assert result == "delivered"
    consumer.handler.assert_not_awaited()
    assert delivery.status == "delivered"
    attempt = session.add.call_args.args[0]
    assert attempt.outcome == "duplicate"
