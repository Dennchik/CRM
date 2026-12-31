"""Повторы, паузы и границы доставки: настоящий сервис с изолированной сессией."""

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest

from app.modules.events import registry, service
from app.modules.events.errors import DeliveryDeferred
from app.modules.events.models import EventDelivery, OutboxEvent


class Context:
    def __init__(self):
        self.error = None

    async def __aenter__(self):
        return self

    async def __aexit__(self, kind, value, traceback):
        self.error = kind


class Session(Context):
    def __init__(self, values):
        super().__init__()
        self.scalar = AsyncMock(side_effect=values)
        self.get = AsyncMock()
        self.add = Mock()
        self.flush = AsyncMock()
        self.transaction = Context()

    def begin(self):
        return self.transaction


def delivery(attempts=1):
    return EventDelivery(
        id=uuid4(),
        event_id=uuid4(),
        consumer_code="test.consumer",
        status="processing",
        locked_by="worker",
        locked_at=datetime.now(UTC),
        replay_count=0,
        attempts=attempts,
    )


@pytest.mark.parametrize("failures,outcome,status", [(0, "retry", "pending"), (2, "dead", "dead")])
async def test_failure_uses_valid_pending_state_and_real_failure_budget(failures, outcome, status):
    row = delivery(attempts=99)
    session = Session([row, failures])
    result = await service._record_delivery_failure(
        lambda: session,
        delivery_id=row.id,
        worker_id="worker",
        max_attempts=3,
        retry_base_seconds=2,
        retry_max_seconds=60,
        error_type="ValueError",
    )
    assert result == outcome and row.status == status
    attempt = session.add.call_args.args[0]
    assert attempt.outcome == outcome and attempt.attempt_no == 99
    assert row.locked_by is None


async def test_deferred_delivery_waits_without_spending_error_budget():
    row = delivery(attempts=100)
    session = Session([row])
    result = await service._record_deferred_delivery(
        lambda: session,
        delivery_id=row.id,
        worker_id="worker",
        reason="product_unavailable",
        retry_seconds=30,
    )
    assert result == "deferred" and row.status == "pending"
    assert row.attempts == 100 and row.last_error == "Deferred:product_unavailable"
    assert row.available_at > datetime.now(UTC)
    assert session.add.call_args.args[0].error_type == "DeliveryDeferred"


@pytest.mark.parametrize("failures,claimed", [(1, True), (3, False)])
async def test_expired_lease_does_not_count_prior_product_pauses(failures, claimed):
    row = delivery(attempts=200)
    row.locked_at = datetime.now(UTC) - timedelta(minutes=5)
    session = Session([failures])
    session.scalars = AsyncMock(return_value=[row])
    ids = await service.claim_pending_deliveries(
        session, worker_id="next-worker", batch_size=10, lease_seconds=30, max_attempts=3
    )
    assert bool(ids) is claimed
    assert row.status == ("processing" if claimed else "dead")


def test_consumer_schema_filter_preserves_legacy_subscribers(monkeypatch):
    monkeypatch.setattr(registry, "_consumers", {})
    handler = AsyncMock()
    registry.register_consumer(registry.EventConsumer("legacy", frozenset({"task.done"}), handler))
    registry.register_consumer(
        registry.EventConsumer("current", frozenset({"task.done"}), handler, 2)
    )
    assert [item.consumer_code for item in registry.consumers_for_event("task.done", 1)] == [
        "legacy"
    ]
    assert [item.consumer_code for item in registry.consumers_for_event("task.done", 2)] == [
        "current",
        "legacy",
    ]


@pytest.fixture
def processing(monkeypatch):
    row = delivery()
    event = OutboxEvent(
        id=row.event_id,
        tenant_id=uuid4(),
        event_type="task.done",
        schema_version=2,
        producer="tasks",
        occurred_at=datetime.now(UTC),
        payload={},
    )
    session = Session([row, uuid4()])
    session.get.return_value = event
    handler = AsyncMock()
    monkeypatch.setattr(
        service,
        "get_consumer",
        lambda code: registry.EventConsumer(code, frozenset({"task.done"}), handler, 2),
    )
    return row, event, session, handler


async def process(row, event, session, **changes):
    return await service.process_delivery(
        lambda: session,
        delivery_id=row.id,
        worker_id="worker",
        max_attempts=3,
        retry_base_seconds=1,
        retry_max_seconds=60,
        expected_tenant_id=changes.get("tenant", event.tenant_id),
    )


async def test_duplicate_inbox_does_not_call_consumer(processing):
    row, event, session, handler = processing
    session.scalar.side_effect = [row, None]
    assert await process(row, event, session) == "delivered"
    handler.assert_not_awaited()
    assert session.add.call_args.args[0].outcome == "duplicate"


async def test_valid_delivery_calls_handler_inside_shared_transaction(processing):
    row, event, session, handler = processing
    assert await process(row, event, session) == "delivered"
    handler.assert_awaited_once()
    assert handler.await_args.args[0] is session
    assert session.transaction.error is None and row.status == "delivered"


async def test_foreign_tenant_is_rejected_before_consumer(processing, monkeypatch):
    row, event, session, handler = processing
    fail = AsyncMock(return_value="dead")
    monkeypatch.setattr(service, "_record_delivery_failure", fail)
    assert await process(row, event, session, tenant=uuid4()) == "dead"
    handler.assert_not_awaited()
    assert session.transaction.error is ValueError


async def test_handler_failure_rolls_back_before_failure_record(processing, monkeypatch):
    row, event, session, handler = processing
    handler.side_effect = ValueError("после изменения")
    fail = AsyncMock(return_value="retry")
    monkeypatch.setattr(service, "_record_delivery_failure", fail)
    assert await process(row, event, session) == "retry"
    assert session.transaction.error is ValueError
    assert fail.await_args.kwargs["error_type"] == "ValueError"


async def test_product_pause_rolls_back_inbox_before_deferral(processing, monkeypatch):
    row, event, session, handler = processing
    handler.side_effect = DeliveryDeferred()
    defer = AsyncMock(return_value="deferred")
    monkeypatch.setattr(service, "_record_deferred_delivery", defer)
    assert await process(row, event, session) == "deferred"
    assert session.transaction.error is DeliveryDeferred
    assert defer.await_args.kwargs["reason"] == "product_unavailable"
