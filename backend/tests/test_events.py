import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from sqlalchemy import func, select

from app.core.config import Settings, get_settings
from app.core.database import get_session_factory
from app.modules.audit.models import AuditLog
from app.modules.events.models import (
    EventDelivery,
    EventDeliveryAttempt,
    InboxMessage,
    OutboxEvent,
)
from app.modules.events.registry import EventConsumer, register_consumer, unregister_consumer
from app.modules.events.schemas import EventEnvelope
from app.modules.events.service import (
    claim_pending_deliveries,
    dispatch_pending_events,
    publish_event,
    replay_dead_delivery,
)
from app.modules.events.worker import run_worker, run_worker_cycle
from tests.test_deals import _headers, _owner


async def test_outbox_write_is_rolled_back_with_business_transaction(client) -> None:
    _, tenant_id = await _owner(client)
    factory = get_session_factory()
    async with factory() as session:
        with pytest.raises(RuntimeError, match="rollback sentinel"):
            async with session.begin():
                await publish_event(
                    session,
                    tenant_id=tenant_id,
                    event_type="tests.transaction.rolled_back",
                    producer="tests",
                    payload={"value": 1},
                )
                raise RuntimeError("rollback sentinel")

    async with factory() as session:
        count = await session.scalar(
            select(func.count())
            .select_from(OutboxEvent)
            .where(
                OutboxEvent.tenant_id == tenant_id,
                OutboxEvent.event_type == "tests.transaction.rolled_back",
            )
        )
    assert count == 0


async def test_worker_dispatches_and_inbox_makes_consumer_idempotent(client) -> None:
    _, tenant_id = await _owner(client)
    consumer_code = "tests.idempotent"
    handled: list[EventEnvelope] = []

    async def handler(session, event: EventEnvelope) -> None:
        handled.append(event)
        session.add(
            AuditLog(
                tenant_id=event.tenant_id,
                action="tests.event.handled",
                details={"event_id": str(event.event_id)},
            )
        )

    register_consumer(EventConsumer(consumer_code, frozenset({"tests.ping"}), handler))
    try:
        factory = get_session_factory()
        async with factory() as session:
            async with session.begin():
                event_id = await publish_event(
                    session,
                    tenant_id=tenant_id,
                    event_type="tests.ping",
                    producer="tests",
                    payload={"message": "hello"},
                )

        settings = get_settings()
        first = await run_worker_cycle(factory, worker_id="test-worker-1", settings=settings)
        second = await run_worker_cycle(factory, worker_id="test-worker-1", settings=settings)
        assert first.events_dispatched == 1
        assert first.deliveries_created == 1
        assert first.deliveries_delivered == 1
        assert second.deliveries_claimed == 0
        assert len(handled) == 1

        async with factory() as session:
            inbox_count = await session.scalar(
                select(func.count())
                .select_from(InboxMessage)
                .where(
                    InboxMessage.consumer_code == consumer_code,
                    InboxMessage.event_id == event_id,
                )
            )
            audit_count = await session.scalar(
                select(func.count())
                .select_from(AuditLog)
                .where(
                    AuditLog.tenant_id == tenant_id,
                    AuditLog.action == "tests.event.handled",
                )
            )
            delivery = await session.scalar(
                select(EventDelivery).where(
                    EventDelivery.consumer_code == consumer_code,
                    EventDelivery.event_id == event_id,
                )
            )
        assert inbox_count == 1
        assert audit_count == 1
        assert delivery is not None and delivery.status == "delivered"
    finally:
        unregister_consumer(consumer_code)


async def test_failed_delivery_moves_to_dead_and_can_be_replayed(client) -> None:
    _, tenant_id = await _owner(client)
    consumer_code = "tests.retryable"

    async def failing_handler(session, event: EventEnvelope) -> None:
        session.add(
            AuditLog(
                tenant_id=event.tenant_id,
                action="tests.failed.partial",
                details={"event_id": str(event.event_id)},
            )
        )
        raise ValueError("controlled failure")

    register_consumer(EventConsumer(consumer_code, frozenset({"tests.retry"}), failing_handler))
    factory = get_session_factory()
    try:
        async with factory() as session:
            async with session.begin():
                event_id = await publish_event(
                    session,
                    tenant_id=tenant_id,
                    event_type="tests.retry",
                    producer="tests",
                    payload={"attempt": "first"},
                )

        settings = Settings(
            event_worker_max_attempts=1,
            event_worker_retry_base_seconds=1,
            event_worker_retry_max_seconds=10,
        )
        result = await run_worker_cycle(factory, worker_id="retry-worker", settings=settings)
        assert result.deliveries_dead == 1
        async with factory() as session:
            delivery = await session.scalar(
                select(EventDelivery).where(
                    EventDelivery.consumer_code == consumer_code,
                    EventDelivery.event_id == event_id,
                )
            )
            assert delivery is not None and delivery.status == "dead"
            assert delivery.attempts == 1
            assert delivery.last_error == "ValueError"
            attempt = await session.scalar(
                select(EventDeliveryAttempt).where(
                    EventDeliveryAttempt.delivery_id == delivery.id,
                    EventDeliveryAttempt.replay_count == 0,
                )
            )
            assert attempt is not None and attempt.outcome == "dead"
            partial_count = await session.scalar(
                select(func.count())
                .select_from(AuditLog)
                .where(
                    AuditLog.tenant_id == tenant_id,
                    AuditLog.action == "tests.failed.partial",
                )
            )
            assert partial_count == 0

        unregister_consumer(consumer_code)
        handled: list[UUID] = []

        async def recovered_handler(session, event: EventEnvelope) -> None:
            handled.append(event.event_id)
            session.add(
                AuditLog(
                    tenant_id=event.tenant_id,
                    action="tests.replayed.handled",
                    details={"event_id": str(event.event_id)},
                )
            )

        register_consumer(
            EventConsumer(consumer_code, frozenset({"tests.retry"}), recovered_handler)
        )
        async with factory() as session:
            async with session.begin():
                replayed = await replay_dead_delivery(
                    session, event_id=event_id, consumer_code=consumer_code
                )
        assert replayed is True
        result = await run_worker_cycle(factory, worker_id="retry-worker-2", settings=settings)
        assert result.deliveries_delivered == 1
        assert handled == [event_id]
        async with factory() as session:
            delivery = await session.scalar(
                select(EventDelivery).where(
                    EventDelivery.consumer_code == consumer_code,
                    EventDelivery.event_id == event_id,
                )
            )
            assert delivery is not None
            replay_attempt = await session.scalar(
                select(EventDeliveryAttempt).where(
                    EventDeliveryAttempt.delivery_id == delivery.id,
                    EventDeliveryAttempt.replay_count == 1,
                    EventDeliveryAttempt.outcome == "delivered",
                )
            )
            handled_count = await session.scalar(
                select(func.count())
                .select_from(AuditLog)
                .where(
                    AuditLog.tenant_id == tenant_id,
                    AuditLog.action == "tests.replayed.handled",
                )
            )
        assert delivery is not None and delivery.replay_count == 1
        assert replay_attempt is not None
        assert handled_count == 1
    finally:
        unregister_consumer(consumer_code)


async def test_expired_delivery_lease_can_be_claimed_by_another_worker(client) -> None:
    _, tenant_id = await _owner(client)
    consumer_code = "tests.lease"

    async def handler(session, event: EventEnvelope) -> None:
        return None

    register_consumer(EventConsumer(consumer_code, frozenset({"tests.lease"}), handler))
    factory = get_session_factory()
    try:
        async with factory() as session:
            async with session.begin():
                await publish_event(
                    session,
                    tenant_id=tenant_id,
                    event_type="tests.lease",
                    producer="tests",
                    payload={},
                )
        async with factory() as session:
            async with session.begin():
                await dispatch_pending_events(session, batch_size=10)
        now = datetime.now(UTC) + timedelta(seconds=2)
        async with factory() as session:
            async with session.begin():
                first_claim = await claim_pending_deliveries(
                    session,
                    worker_id="worker-old",
                    batch_size=10,
                    lease_seconds=30,
                    max_attempts=8,
                    now=now,
                )
        assert len(first_claim) == 1
        async with factory() as session:
            async with session.begin():
                delivery = await session.scalar(
                    select(EventDelivery).where(EventDelivery.id == first_claim[0])
                )
                assert delivery is not None
                delivery.locked_at = now - timedelta(seconds=60)
        async with factory() as session:
            async with session.begin():
                second_claim = await claim_pending_deliveries(
                    session,
                    worker_id="worker-new",
                    batch_size=10,
                    lease_seconds=30,
                    max_attempts=8,
                    now=now,
                )
        assert second_claim == first_claim
        async with factory() as session:
            delivery = await session.get(EventDelivery, first_claim[0])
            assert delivery is not None and delivery.locked_by == "worker-new"
            assert delivery.attempts == 2
            lease_attempt = await session.scalar(
                select(EventDeliveryAttempt).where(
                    EventDeliveryAttempt.delivery_id == delivery.id,
                    EventDeliveryAttempt.outcome == "lease_expired",
                )
            )
            assert lease_attempt is not None
    finally:
        unregister_consumer(consumer_code)


async def test_deal_won_event_is_written_by_the_domain_transaction(client) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    pipelines = await client.get("/api/v1/pipelines", headers=headers)
    stages = pipelines.json()["items"][0]["stages"]
    open_stage = next(stage for stage in stages if stage.get("outcome") not in {"won", "lost"})
    won_stage = next(stage for stage in stages if stage.get("outcome") == "won")
    created = await client.post(
        "/api/v1/deals",
        json={"title": "Outbox deal transition", "stage_id": open_stage["id"]},
        headers=headers,
    )
    assert created.status_code == 201
    updated = await client.patch(
        f"/api/v1/deals/{created.json()['id']}",
        json={"stage_id": won_stage["id"]},
        headers=headers,
    )
    assert updated.status_code == 200

    async with get_session_factory()() as session:
        event = await session.scalar(
            select(OutboxEvent).where(
                OutboxEvent.tenant_id == tenant_id,
                OutboxEvent.event_type == "crm.deal.won",
                OutboxEvent.payload["deal_id"].astext == created.json()["id"],
            )
        )
    assert event is not None
    assert event.producer == "crm"
    assert event.schema_version == 1


async def test_worker_stops_gracefully_when_stop_event_is_set(client) -> None:
    stop_event = asyncio.Event()
    settings = Settings(
        event_worker_poll_interval_seconds=0.1,
        relationship_retention_interval_seconds=86400,
    )
    task = asyncio.create_task(run_worker(stop_event, get_session_factory(), settings))
    await asyncio.sleep(0.05)
    stop_event.set()
    await asyncio.wait_for(task, timeout=2)
    assert task.done()
