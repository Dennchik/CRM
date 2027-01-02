"""Публичные контракты автоматизации без подключения к базам."""

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.core.schemas import ListQuery
from app.core.tenant import TenantContext
from app.modules.activities import service as activities
from app.modules.activities.contracts import CompletedTaskActivity
from app.modules.activities.models import Activity
from app.modules.events.errors import DeliveryDeferred
from app.modules.events.schemas import EventEnvelope
from app.modules.product_registry import interactions
from app.modules.product_registry import service as products
from app.modules.product_registry.models import TenantProductConfiguration
from app.modules.tasks import events
from app.modules.tasks.models import Task
from app.platform_core.automations import task_activity
from app.platform_core.product_registry.contracts import PLATFORM_INTERACTIONS_KEY
from app.platform_core.product_registry.manifests import TASKS_MANIFEST


def enabled_state():
    return interactions.InteractionState(
        enabled=True, version=uuid4(), enabled_at=datetime.now(UTC)
    )


def completed_fact(**changes):
    return events.TaskCompletedFact(
        task_id=uuid4(),
        title="Подготовить предложение",
        actor_id=uuid4(),
        completed_at=datetime.now(UTC),
        interaction_version=uuid4(),
        **changes,
    )


def envelope(fact, **changes):
    values = dict(
        event_id=uuid4(),
        event_type=events.TASK_COMPLETED,
        schema_version=2,
        tenant_id=uuid4(),
        producer="tasks",
        occurred_at=fact.completed_at,
        payload=fact.model_dump(mode="json"),
    )
    return EventEnvelope(**{**values, **changes})


async def test_default_does_not_enable_interaction():
    session = SimpleNamespace(get=AsyncMock(return_value=None))
    assert not (await interactions.get_state(session, uuid4())).enabled


@pytest.mark.parametrize("value", ["true", 1, None])
def test_setting_rejects_non_boolean(value):
    with pytest.raises(ValidationError):
        interactions.InteractionUpdate(enabled=value)


def test_enabled_setting_requires_revision_and_time():
    with pytest.raises(ValidationError):
        interactions.InteractionState(enabled=True)


@pytest.mark.parametrize(
    "changes",
    [
        {"unknown": "data"},
        {"task_id": "invalid"},
        {"completed_at": datetime.now()},
        {"title": "x" * 201},
    ],
)
def test_completion_contract_rejects_invalid_fields(changes):
    fact = completed_fact().model_dump(mode="json")
    with pytest.raises(ValidationError):
        events.TaskCompletedFact.model_validate({**fact, **changes})


@pytest.mark.parametrize("enabled", [False, True])
async def test_publisher_keeps_legacy_or_captures_immutable_snapshot(monkeypatch, enabled):
    state = enabled_state() if enabled else interactions.InteractionState()
    monkeypatch.setattr(events, "get_state", AsyncMock(return_value=state))
    publish = AsyncMock(return_value=uuid4())
    monkeypatch.setattr(events, "publish_event", publish)
    context = TenantContext(uuid4(), uuid4(), "member")
    task = Task(
        id=uuid4(),
        title="Первоначальное название",
        completed_at=datetime.now(UTC),
        company_id=uuid4(),
    )
    session = SimpleNamespace(commit=AsyncMock())
    await events.publish_task_completion(session, context, task)
    task.title = "Изменено позже"
    args = publish.await_args.kwargs
    assert args["tenant_id"] == context.tenant_id
    if enabled:
        fact = events.TaskCompletedFact.model_validate(args["payload"])
        assert fact.title == "Первоначальное название" and fact.actor_id == context.user_id
        assert fact.company_id == task.company_id and fact.interaction_version == state.version
        assert args["schema_version"] == 2
    else:
        assert args["payload"] == {"task_id": str(task.id)}
        assert "schema_version" not in args
    session.commit.assert_not_awaited()


@pytest.fixture
def consumer(monkeypatch):
    fact = completed_fact(company_id=uuid4())
    state = enabled_state().model_copy(update={"version": fact.interaction_version})
    monkeypatch.setattr(task_activity, "get_state", AsyncMock(return_value=state))
    monkeypatch.setattr(task_activity, "ensure_product_active", AsyncMock())
    writer = AsyncMock(return_value=uuid4())
    monkeypatch.setattr(task_activity, "record_task_completion_activity", writer)
    audit = AsyncMock()
    monkeypatch.setattr(task_activity.audit, "record", audit)
    return fact, state, writer, audit


async def test_consumer_calls_only_public_receiver_contract(consumer):
    fact, _, writer, _ = consumer
    event = envelope(fact)
    session = object()
    await task_activity.handle_task_completion(session, event)
    writer.assert_awaited_once()
    command = writer.await_args.args[2]
    assert writer.await_args.args[:2] == (session, event.tenant_id)
    assert command.source_event_id == event.event_id and command.actor_id == fact.actor_id
    assert command.company_id == fact.company_id and command.completed_at == fact.completed_at


@pytest.mark.parametrize(
    "changes",
    [
        {"schema_version": 1},
        {"schema_version": 3},
        {"producer": "crm"},
        {"event_type": "crm.deal.won"},
    ],
)
async def test_consumer_rejects_wrong_contract_before_writing(consumer, changes):
    fact, _, writer, _ = consumer
    with pytest.raises(ValueError):
        await task_activity.handle_task_completion(object(), envelope(fact, **changes))
    writer.assert_not_awaited()


@pytest.mark.parametrize("status", [403, 409])
async def test_temporarily_unavailable_product_defers_without_write(consumer, monkeypatch, status):
    fact, _, writer, _ = consumer
    monkeypatch.setattr(
        task_activity, "ensure_product_active", AsyncMock(side_effect=HTTPException(status))
    )
    with pytest.raises(DeliveryDeferred):
        await task_activity.handle_task_completion(object(), envelope(fact))
    writer.assert_not_awaited()


@pytest.mark.parametrize("enabled", [False, True])
async def test_disabled_or_changed_configuration_is_audited(consumer, monkeypatch, enabled):
    fact, _, writer, audit = consumer
    state = enabled_state() if enabled else interactions.InteractionState()
    monkeypatch.setattr(task_activity, "get_state", AsyncMock(return_value=state))
    await task_activity.handle_task_completion(object(), envelope(fact))
    writer.assert_not_awaited()
    assert audit.await_args.kwargs["details"]["reason"] == "configuration_changed"


async def test_unexpected_error_is_not_treated_as_product_pause(consumer, monkeypatch):
    fact, _, writer, _ = consumer
    monkeypatch.setattr(
        task_activity, "ensure_product_active", AsyncMock(side_effect=HTTPException(500))
    )
    with pytest.raises(HTTPException):
        await task_activity.handle_task_completion(object(), envelope(fact))
    writer.assert_not_awaited()


@pytest.mark.parametrize("available", [False, True])
async def test_receiver_filters_targets_and_never_commits(monkeypatch, available):
    tenant, actor = uuid4(), uuid4()
    command = CompletedTaskActivity(
        source_event_id=uuid4(),
        task_id=uuid4(),
        task_title="Проверка",
        actor_id=actor,
        completed_at=datetime.now(UTC),
        company_id=uuid4(),
        deal_id=uuid4(),
    )
    session = SimpleNamespace(
        scalar=AsyncMock(
            side_effect=[
                SimpleNamespace(archived_at=None) if available else None,
                SimpleNamespace(archived_at=datetime.now(UTC)),
            ]
        ),
        add=Mock(),
        flush=AsyncMock(),
        commit=AsyncMock(),
    )
    audit = AsyncMock()
    monkeypatch.setattr(activities.audit_service, "record", audit)
    monkeypatch.setattr(activities, "_author_name", AsyncMock(return_value="Автор действия"))
    await activities.record_task_completion_activity(session, tenant, command)
    for call in session.scalar.await_args_list:
        assert tenant in call.args[0].compile().params.values()
    added = [
        call.args[0] for call in session.add.call_args_list if isinstance(call.args[0], Activity)
    ]
    assert len(added) == int(available)
    if available:
        assert added[0].author_id == actor and added[0].company_id == command.company_id
        assert added[0].deal_id is None and added[0].happened_at == command.completed_at
    else:
        assert audit.await_args.kwargs["details"]["reason"] == "no_available_targets"
    session.commit.assert_not_awaited()


@pytest.fixture
def configuration(monkeypatch):
    context = TenantContext(uuid4(), uuid4(), "owner")
    row = TenantProductConfiguration(
        tenant_id=context.tenant_id, product_code="tasks", configuration={}
    )
    session = SimpleNamespace(
        get=AsyncMock(return_value=row),
        scalar=AsyncMock(),
        add=Mock(),
        flush=AsyncMock(),
        commit=AsyncMock(),
    )
    monkeypatch.setattr(
        products,
        "_lock_tenant_installations",
        AsyncMock(return_value={"tasks": SimpleNamespace(status="active")}),
    )
    monkeypatch.setattr(products, "ensure_product_active", AsyncMock())
    monkeypatch.setattr(products, "get_product_manifest", lambda code: TASKS_MANIFEST)
    monkeypatch.setattr(products, "_require_entitlement", AsyncMock())
    monkeypatch.setattr(interactions.audit, "record", AsyncMock())
    return context, row, session


async def test_enabling_has_generation_and_checks_stale_updates(configuration):
    context, row, session = configuration
    enabled = await interactions.configure(
        session, context, interactions.InteractionUpdate(enabled=True)
    )
    assert enabled.enabled and enabled.version and enabled.enabled_at
    with pytest.raises(HTTPException) as error:
        await interactions.configure(
            session, context, interactions.InteractionUpdate(enabled=False)
        )
    assert error.value.status_code == 409
    disabled = await interactions.configure(
        session,
        context,
        interactions.InteractionUpdate(enabled=False, expected_version=enabled.version),
    )
    assert not disabled.enabled and disabled.version != enabled.version
    assert PLATFORM_INTERACTIONS_KEY in row.configuration


async def test_product_configuration_cannot_erase_or_expose_platform_settings(configuration):
    context, row, session = configuration
    await interactions.configure(session, context, interactions.InteractionUpdate(enabled=True))
    saved = dict(row.configuration)
    await products.update_product_configuration(
        session, context.tenant_id, context.user_id, "tasks", {}
    )
    assert row.configuration == saved
    assert await products.get_product_configuration(session, context.tenant_id, "tasks") == {}
    with pytest.raises(HTTPException):
        await products.update_product_configuration(
            session, context.tenant_id, context.user_id, "tasks", {PLATFORM_INTERACTIONS_KEY: {}}
        )


async def test_member_cannot_enable_interaction(configuration):
    context, _, session = configuration
    with pytest.raises(HTTPException) as error:
        await interactions.configure(
            session,
            TenantContext(context.tenant_id, context.user_id, "member"),
            interactions.InteractionUpdate(enabled=True),
        )
    assert error.value.status_code == 403
    session.commit.assert_not_awaited()


async def test_inactive_product_prevents_enabling(configuration, monkeypatch):
    context, _, session = configuration
    monkeypatch.setattr(
        products, "ensure_product_active", AsyncMock(side_effect=HTTPException(409))
    )
    with pytest.raises(HTTPException):
        await interactions.configure(session, context, interactions.InteractionUpdate(enabled=True))
    session.commit.assert_not_awaited()


@pytest.mark.parametrize("field", ["company_id", "contact_id", "deal_id", "lead_id"])
async def test_history_filters_both_rows_and_count_by_tenant_and_entity(field):
    tenant_id, target_id = uuid4(), uuid4()
    session = SimpleNamespace(
        execute=AsyncMock(return_value=SimpleNamespace(all=lambda: [])),
        scalar=AsyncMock(return_value=0),
    )
    rows, total = await activities.list_activities(
        session,
        tenant_id,
        ListQuery(sort_by="author_name", order="asc"),
        **{field: target_id},
    )
    assert rows == [] and total == 0
    for statement in [session.execute.await_args.args[0], session.scalar.await_args.args[0]]:
        compiled = statement.compile()
        assert tenant_id in compiled.params.values()
        assert target_id in compiled.params.values()
        assert f"activities.{field} =" in str(compiled)
        assert "activities.tenant_id =" in str(compiled)
    assert "ORDER BY activities.author_name ASC" in str(session.execute.await_args.args[0])


@pytest.fixture(autouse=True)
def no_additional_rules(monkeypatch):
    monkeypatch.setattr(events,"list_rule_states",AsyncMock(return_value=[]))
