"""Core Outbox проверяется на PostgreSQL crystal_crm_test, отдельно от живого Core."""

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from pydantic import ValidationError
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.identity_access.create_organization import (
    create_organization_for_existing_user,
)
from app.application.identity_access.deactivate_core_member import deactivate_core_member
from app.application.identity_access.transfer_organization_ownership import (
    transfer_organization_ownership,
)
from app.core.config import get_settings
from app.core.database import get_core_session_factory
from app.core.tenant import TenantContext
from app.modules.identity_access.schemas import CreateOrganizationRequest
from app.platform_core.database_registry.models import (
    DatabaseCluster,
    TenantDatabaseOperation,
    TenantDatabasePlacement,
)
from app.platform_core.database_registry.operations import complete_operation
from app.platform_core.events.handlers import core_subscriptions
from app.platform_core.events.models import CoreEventAttempt, CoreInboxMessage, CoreOutboxEvent
from app.platform_core.events.schemas import (
    MembershipDeactivated,
    OperationCompleted,
    ProvisionRequested,
)
from app.platform_core.events.service import (
    CoreEventConflict,
    CoreSubscription,
    publish_core_event,
    retry_core_event,
    run_core_cycle,
)
from app.platform_core.identity.models import Membership, Organization, User


async def _context(_client: AsyncClient) -> tuple[TenantContext, UUID]:
    tenant_id = uuid4()
    owner_id = uuid4()
    async with get_core_session_factory()() as session, session.begin():
        cluster = DatabaseCluster(
            code="core-test-" + uuid4().hex[:12],
            host="127.0.0.1",
            port=5434,
            ssl_mode="disable",
            provisioning_secret_ref="test/absent",
        )
        session.add_all(
            [
                Organization(
                    id=tenant_id,
                    name="Core test organization",
                    slug="core-test-" + tenant_id.hex[:12],
                ),
                User(
                    id=owner_id,
                    email=f"core-test-{owner_id.hex[:12]}@example.com",
                    full_name="Core Test Owner",
                    password_hash="unused-test-hash",
                ),
                cluster,
            ]
        )
        await session.flush()
        session.add(
            Membership(tenant_id=tenant_id, user_id=owner_id, role_code="owner")
        )
        placement = TenantDatabasePlacement(
            tenant_id=tenant_id,
            cluster_id=cluster.id,
            database_name="never_created_" + uuid4().hex[:12],
            secret_ref="test/absent/runtime",
            migration_secret_ref="test/absent/migration",
            status="provisioning",
        )
        session.add(placement)
        await session.flush()
        return TenantContext(tenant_id, owner_id, "owner"), placement.id


async def _publish(context: TenantContext, placement_id: UUID, key: str | None = None) -> UUID:
    async with get_core_session_factory()() as session, session.begin():
        return await publish_core_event(
            session,
            ProvisionRequested(
                tenant_id=context.tenant_id,
                placement_id=placement_id,
                owner_user_id=context.user_id,
            ),
            event_key=key,
        )


async def test_core_publish_rolls_back_with_business_change(client: AsyncClient) -> None:
    context, placement_id = await _context(client)
    async with get_core_session_factory()() as session:
        before = await session.scalar(select(User.full_name).where(User.id == context.user_id))
    with pytest.raises(RuntimeError):
        async with get_core_session_factory()() as session, session.begin():
            user = await session.get(User, context.user_id)
            assert user is not None
            user.full_name = "Не должно сохраниться"
            await publish_core_event(
                session,
                ProvisionRequested(
                    tenant_id=context.tenant_id,
                    placement_id=placement_id,
                    owner_user_id=context.user_id,
                ),
            )
            raise RuntimeError("Откат бизнес-транзакции")
    async with get_core_session_factory()() as session:
        assert await session.scalar(select(func.count()).select_from(CoreOutboxEvent)) == 0
        assert (
            await session.scalar(select(User.full_name).where(User.id == context.user_id)) == before
        )


async def test_core_publish_key_and_payload_contract(client: AsyncClient) -> None:
    context, placement_id = await _context(client)
    first = await _publish(context, placement_id, "request")
    assert first == await _publish(context, placement_id, "request")
    with pytest.raises(CoreEventConflict):
        await _publish(context, uuid4(), "request")
    with pytest.raises(ValidationError):
        ProvisionRequested.model_validate(
            {
                "tenant_id": str(context.tenant_id),
                "placement_id": str(placement_id),
                "owner_user_id": str(context.user_id),
                "password": "forbidden",
            }
        )


async def test_core_dispatch_to_real_tdm_consumer_is_atomic_and_idempotent(
    client: AsyncClient,
) -> None:
    context, placement_id = await _context(client)
    event_id = await _publish(context, placement_id)
    results = await asyncio.gather(
        *[run_core_cycle(get_core_session_factory(), get_settings()) for _ in range(2)]
    )
    assert sum(result.dispatched for result in results) == 1
    async with get_core_session_factory()() as session:
        operation = await session.scalar(select(TenantDatabaseOperation))
        assert operation is not None and operation.operation_type == "provision"
        registration = operation.payload["registration"]
        assert isinstance(registration, dict)
        assert registration["organization_id"] == str(context.tenant_id)
        assert await session.scalar(select(func.count()).select_from(CoreInboxMessage)) == 1
        assert await session.scalar(select(func.count()).select_from(CoreEventAttempt)) == 1
        event = await session.get(CoreOutboxEvent, event_id)
        assert event is not None and event.status == "dispatched"
    assert (await run_core_cycle(get_core_session_factory(), get_settings())).dispatched == 0


async def test_core_handler_failure_rolls_back_all_consumers_and_can_replay(
    client: AsyncClient,
) -> None:
    context, placement_id = await _context(client)
    event_id = await _publish(context, placement_id)

    async def fail(_session: AsyncSession, _event: CoreOutboxEvent) -> None:
        raise RuntimeError("Не сохранять секретный текст исключения")

    real = core_subscriptions()[0]
    subscriptions = (real, CoreSubscription("test.failure", real.event_type, fail))
    settings = get_settings().model_copy(update={"event_worker_max_attempts": 1})
    assert (
        await run_core_cycle(get_core_session_factory(), settings, subscriptions=subscriptions)
    ).dead == 1
    async with get_core_session_factory()() as session:
        assert await session.scalar(select(func.count()).select_from(TenantDatabaseOperation)) == 0
        assert await session.scalar(select(func.count()).select_from(CoreInboxMessage)) == 0
        event = await session.get(CoreOutboxEvent, event_id)
        assert (
            event is not None and event.last_error_type == "RuntimeError" and event.status == "dead"
        )
        assert event.attempts == 1
    async with get_core_session_factory()() as session, session.begin():
        await retry_core_event(session, event_id)
    assert (await run_core_cycle(get_core_session_factory(), settings)).dispatched == 1
    async with get_core_session_factory()() as session:
        assert await session.scalar(select(func.count()).select_from(CoreEventAttempt)) == 2
        assert await session.scalar(select(func.count()).select_from(CoreInboxMessage)) == 1
        assert await session.scalar(select(func.count()).select_from(TenantDatabaseOperation)) == 1


async def test_core_retry_backoff_then_success(client: AsyncClient) -> None:
    context, placement_id = await _context(client)
    event_id = await _publish(context, placement_id)

    async def fail(_session: AsyncSession, _event: CoreOutboxEvent) -> None:
        raise RuntimeError("Временная ошибка")

    subscription = core_subscriptions()[0]
    result = await run_core_cycle(
        get_core_session_factory(),
        get_settings(),
        subscriptions=(CoreSubscription("test.retry", subscription.event_type, fail),),
    )
    assert result.retried == 1
    assert (await run_core_cycle(get_core_session_factory(), get_settings())).dispatched == 0
    async with get_core_session_factory()() as session, session.begin():
        event = await session.get(CoreOutboxEvent, event_id)
        assert event is not None
        event.available_at = datetime.now(UTC) - timedelta(seconds=1)
    assert (await run_core_cycle(get_core_session_factory(), get_settings())).dispatched == 1


async def test_core_unrouted_fact_is_retained_and_does_not_starve_requests(
    client: AsyncClient,
) -> None:
    context, placement_id = await _context(client)
    async with get_core_session_factory()() as session, session.begin():
        unknown = await publish_core_event(
            session,
            OperationCompleted(
                tenant_id=context.tenant_id,
                operation_id=uuid4(),
                placement_id=placement_id,
                operation_type="validate",
            ),
        )
    await _publish(context, placement_id)
    settings = get_settings().model_copy(update={"event_worker_batch_size": 1})
    assert (await run_core_cycle(get_core_session_factory(), settings)).dispatched == 1
    async with get_core_session_factory()() as session:
        event = await session.get(CoreOutboxEvent, unknown)
        assert event is not None and event.status == "pending" and event.attempts == 0


async def test_core_fact_and_inbox_are_db_immutable(client: AsyncClient) -> None:
    context, placement_id = await _context(client)
    event_id = await _publish(context, placement_id)
    await run_core_cycle(get_core_session_factory(), get_settings())
    for sql in [
        "UPDATE core_outbox_events SET payload='{}'::jsonb WHERE id=:event",
        "DELETE FROM core_inbox_messages WHERE event_id=:event",
        "DELETE FROM core_event_attempts WHERE event_id=:event",
    ]:
        with pytest.raises(IntegrityError):
            async with get_core_session_factory()() as session, session.begin():
                await session.execute(text(sql), {"event": event_id})


async def test_tdm_completion_and_core_fact_commit_together(client: AsyncClient) -> None:
    context, placement_id = await _context(client)
    await _publish(context, placement_id)
    await run_core_cycle(get_core_session_factory(), get_settings())
    async with get_core_session_factory()() as session, session.begin():
        operation = await session.scalar(select(TenantDatabaseOperation))
        assert operation is not None
        operation_id = operation.id
        operation.status = "running"
        operation.lease_owner = "test-worker"
    with pytest.raises(RuntimeError):
        async with get_core_session_factory()() as session, session.begin():
            assert await complete_operation(
                session, operation_id=operation_id, worker_id="test-worker"
            )
            raise RuntimeError("Откат завершения")
    async with get_core_session_factory()() as session:
        assert (
            await session.scalar(
                select(func.count())
                .select_from(CoreOutboxEvent)
                .where(CoreOutboxEvent.event_type == OperationCompleted.event_type)
            )
            == 0
        )
    async with get_core_session_factory()() as session, session.begin():
        assert await complete_operation(session, operation_id=operation_id, worker_id="test-worker")
        assert not await complete_operation(
            session, operation_id=operation_id, worker_id="test-worker"
        )
    async with get_core_session_factory()() as session:
        assert (
            await session.scalar(
                select(func.count())
                .select_from(CoreOutboxEvent)
                .where(CoreOutboxEvent.event_type == OperationCompleted.event_type)
            )
            == 1
        )


async def _member(context: TenantContext, placement_id: UUID) -> UUID:
    async with get_core_session_factory()() as session, session.begin():
        placement = await session.get(TenantDatabasePlacement, placement_id)
        assert placement is not None
        placement.status = "ready"
        member = User(
            email=uuid4().hex + "@example.com", full_name="Сотрудник", password_hash="unused"
        )
        session.add(member)
        await session.flush()
        session.add(Membership(tenant_id=context.tenant_id, user_id=member.id, role_code="member"))
        return member.id


async def test_core_concurrent_deactivation_publishes_one_fact(client: AsyncClient) -> None:
    context, placement_id = await _context(client)
    member_id = await _member(context, placement_id)

    async def deactivate() -> None:
        async with get_core_session_factory()() as session:
            await deactivate_core_member(session, context, member_id)

    await asyncio.gather(deactivate(), deactivate())
    async with get_core_session_factory()() as session:
        assert (
            await session.scalar(
                select(Membership.is_active).where(
                    Membership.tenant_id == context.tenant_id, Membership.user_id == member_id
                )
            )
            is False
        )
        assert (
            await session.scalar(
                select(func.count())
                .select_from(CoreOutboxEvent)
                .where(CoreOutboxEvent.event_type == MembershipDeactivated.event_type)
            )
            == 1
        )
    await run_core_cycle(get_core_session_factory(), get_settings())
    async with get_core_session_factory()() as session:
        assert await session.scalar(select(func.count()).select_from(TenantDatabaseOperation)) == 1


@pytest.mark.parametrize("stage", ["core", "tenant"])
async def test_core_deactivation_retries_only_failed_stage(client: AsyncClient, stage: str) -> None:
    context, placement_id = await _context(client)
    member_id = await _member(context, placement_id)
    async with get_core_session_factory()() as session:
        await deactivate_core_member(session, context, member_id)
    if stage == "tenant":
        await run_core_cycle(get_core_session_factory(), get_settings())
    async with get_core_session_factory()() as session, session.begin():
        event = await session.scalar(select(CoreOutboxEvent))
        assert event is not None
        event_id = event.id
        if stage == "core":
            event.status = "dead"
            event.attempts = 8
        else:
            operation = await session.scalar(select(TenantDatabaseOperation))
            assert operation is not None
            operation_id = operation.id
            operation.status = "failed"
            operation.attempt_count = 8
            operation.error_code = "membership_deactivation_tenant_step_failed"
    async with get_core_session_factory()() as session:
        await deactivate_core_member(session, context, member_id)
    async with get_core_session_factory()() as session:
        events = list(await session.scalars(select(CoreOutboxEvent)))
        assert len(events) == 1 and events[0].id == event_id
        if stage == "core":
            assert events[0].status == "pending" and events[0].replay_count == 1
        else:
            assert events[0].status == "dispatched" and events[0].replay_count == 0
            operations = list(await session.scalars(select(TenantDatabaseOperation)))
            assert len(operations) == 1 and operations[0].id == operation_id
            assert operations[0].status == "queued" and operations[0].attempt_count == 0
            assert operations[0].error_code is None


async def test_existing_user_can_create_second_independent_organization(
    client: AsyncClient,
) -> None:
    from unittest.mock import AsyncMock

    context, placement_id = await _context(client)
    async with get_core_session_factory()() as session:
        placement = await session.get(TenantDatabasePlacement, placement_id)
        assert placement is not None
        cluster = await session.get(DatabaseCluster, placement.cluster_id)
        assert cluster is not None

    settings = get_settings().model_copy(
        update={"tdm_default_cluster_code": cluster.code}
    )
    secret_provider = AsyncMock()
    payload = CreateOrganizationRequest(
        organization_name="Вторая независимая компания",
        organization_slug="second-independent-company",
    )

    async with get_core_session_factory()() as session:
        organization = await create_organization_for_existing_user(
            session,
            context.user_id,
            payload,
            settings=settings,
            secret_provider=secret_provider,
        )

    assert organization.is_active is False
    secret_provider.store.assert_awaited()
    async with get_core_session_factory()() as session:
        original_membership = await session.scalar(
            select(Membership).where(
                Membership.tenant_id == context.tenant_id,
                Membership.user_id == context.user_id,
            )
        )
        new_membership = await session.scalar(
            select(Membership).where(
                Membership.tenant_id == organization.id,
                Membership.user_id == context.user_id,
            )
        )
        new_placement = await session.scalar(
            select(TenantDatabasePlacement).where(
                TenantDatabasePlacement.tenant_id == organization.id
            )
        )
        provision_event = await session.scalar(
            select(CoreOutboxEvent).where(
                CoreOutboxEvent.event_type == ProvisionRequested.event_type,
                CoreOutboxEvent.tenant_id == organization.id,
            )
        )

    assert original_membership is not None and original_membership.role_code == "owner"
    assert new_membership is not None and new_membership.role_code == "owner"
    assert new_placement is not None and new_placement.status == "provisioning"
    assert provision_event is not None


async def test_ownership_transfer_keeps_former_owner_as_admin(
    client: AsyncClient,
) -> None:
    context, placement_id = await _context(client)
    new_owner_id = await _member(context, placement_id)

    async with get_core_session_factory()() as session:
        await transfer_organization_ownership(session, context, new_owner_id)

    async with get_core_session_factory()() as session:
        former_owner = await session.scalar(
            select(Membership).where(
                Membership.tenant_id == context.tenant_id,
                Membership.user_id == context.user_id,
            )
        )
        new_owner = await session.scalar(
            select(Membership).where(
                Membership.tenant_id == context.tenant_id,
                Membership.user_id == new_owner_id,
            )
        )

    assert former_owner is not None and former_owner.role_code == "admin"
    assert new_owner is not None and new_owner.role_code == "owner"
