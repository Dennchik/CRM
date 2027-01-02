"""Независимые правила: маршрутизация, изоляция настроек и совместимость фактов."""

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.core.tenant import TenantContext
from app.modules.events import registry
from app.modules.events.schemas import EventEnvelope
from app.modules.product_registry import interactions
from app.modules.tasks import events
from app.platform_core.automations import task_activity


@pytest.mark.parametrize("base", [interactions.TASK_PROFILE, interactions.WAREHOUSE_PROFILE])
async def test_named_state_is_scoped_and_missing_rule_is_not_default(base):
    tenant = uuid4()
    identifier = uuid4()
    selected = interactions.rule_profile(base, identifier)
    state = interactions.InteractionState(designer={"draft": base.definition()})
    row = SimpleNamespace(
        configuration={"__platform_interactions": {selected.code: state.model_dump(mode="json")}}
    )
    session = SimpleNamespace(get=AsyncMock(return_value=row))
    assert (
        await interactions.get_state(session, tenant, selected)
    ).designer.draft == base.definition()
    session.get.assert_awaited_with(interactions.TenantProductConfiguration, (tenant, base.product))
    with pytest.raises(HTTPException) as error:
        await interactions.get_state(session, tenant, interactions.rule_profile(base, uuid4()))
    assert error.value.status_code == 404


async def test_new_rule_is_disabled_and_preserves_existing_configuration(monkeypatch):
    tenant = uuid4()
    context = TenantContext(tenant, uuid4(), "owner")
    row = SimpleNamespace(
        configuration={
            "setting": "preserved",
            "__platform_interactions": {interactions.TASK_PROFILE.code: {"enabled": False}},
        }
    )
    session = SimpleNamespace(get=AsyncMock(return_value=row), commit=AsyncMock(), add=Mock())
    monkeypatch.setattr(
        interactions.products,
        "_lock_tenant_installations",
        AsyncMock(return_value={"tasks": object()}),
    )
    monkeypatch.setattr(interactions.audit, "record", AsyncMock())
    result = await interactions.create_rule(
        session, context, interactions.RuleCreate(name="Новое"), interactions.TASK_PROFILE
    )
    namespace = interactions.platform_namespace(row.configuration)
    assert row.configuration["setting"] == "preserved" and namespace[
        interactions.INTERACTION_CODE
    ] == {"enabled": False}
    selected = interactions.rule_profile(interactions.TASK_PROFILE, result["id"])
    assert not namespace[selected.code]["enabled"]
    assert namespace[selected.code]["designer"]["draft"]["name"] == "Новое"


async def test_catalog_limit_never_changes_existing_rules(monkeypatch):
    context = TenantContext(uuid4(), uuid4(), "owner")
    session = SimpleNamespace(commit=AsyncMock())
    monkeypatch.setattr(
        interactions.products,
        "_lock_tenant_installations",
        AsyncMock(return_value={"tasks": object()}),
    )
    monkeypatch.setattr(interactions, "list_rule_states", AsyncMock(return_value=[None] * 20))
    with pytest.raises(HTTPException) as error:
        await interactions.create_rule(
            session, context, interactions.RuleCreate(name="Лишнее"), interactions.TASK_PROFILE
        )
    assert error.value.status_code == 409
    session.commit.assert_not_awaited()


async def test_rule_consumer_isolated_and_validates_address(monkeypatch):
    handler = AsyncMock()
    base = registry.EventConsumer("test.rules", frozenset({"test.event"}), handler, 2, True)
    monkeypatch.setattr(registry, "_consumers", {base.consumer_code: base})
    first, second = uuid4(), uuid4()
    selected = registry.consumers_for_event("test.event", 3, first)[0]
    assert (
        selected.consumer_code
        != registry.consumers_for_event("test.event", 3, second)[0].consumer_code
    )
    event = EventEnvelope(
        event_id=uuid4(),
        event_type="test.event",
        schema_version=3,
        tenant_id=uuid4(),
        producer="test",
        occurred_at=datetime.now(UTC),
        payload={"rule_id": str(first)},
    )
    await registry.get_consumer(selected.consumer_code).handler(None, event)
    handler.assert_awaited_once()
    with pytest.raises(ValueError):
        await registry.get_consumer(registry.rule_consumer(base, second).consumer_code).handler(
            None, event
        )
    assert registry.get_consumer(base.consumer_code + ".rule.invalid") is None
    assert registry.consumers_for_event("test.event", 2)[0] is base


async def test_publisher_creates_separate_named_facts_even_if_default_disabled(monkeypatch):
    now = datetime.now(UTC)
    context = TenantContext(uuid4(), uuid4(), "owner")
    rules = []
    for _ in range(2):
        selected = interactions.rule_profile(interactions.TASK_PROFILE, uuid4())
        rules.append(
            (selected, interactions.InteractionState(enabled=True, version=uuid4(), enabled_at=now))
        )
    monkeypatch.setattr(events, "list_rule_states", AsyncMock(return_value=rules))
    monkeypatch.setattr(
        events, "get_state", AsyncMock(return_value=interactions.InteractionState())
    )
    publish = AsyncMock(return_value=uuid4())
    monkeypatch.setattr(events, "publish_event", publish)
    task = SimpleNamespace(
        id=uuid4(),
        title="Задача",
        completed_at=now,
        company_id=None,
        contact_id=None,
        deal_id=None,
        lead_id=None,
    )
    await events.publish_task_completion(None, context, task)
    facts = [
        call.kwargs for call in publish.await_args_list if call.kwargs.get("schema_version") == 3
    ]
    assert len(facts) == 2 and len({item["payload"]["rule_id"] for item in facts}) == 2
    assert [item["payload"]["interaction_version"] for item in facts] == [
        str(state.version) for _, state in rules
    ]
    assert publish.await_args_list[-1].kwargs["payload"] == {"task_id": str(task.id)}


async def test_handler_reads_named_rule_in_event_tenant(monkeypatch):
    identifier = uuid4()
    version = uuid4()
    now = datetime.now(UTC)
    state = interactions.InteractionState(enabled=False)
    get = AsyncMock(return_value=state)
    monkeypatch.setattr(task_activity, "get_state", get)
    monkeypatch.setattr(task_activity, "ensure_product_active", AsyncMock())
    monkeypatch.setattr(task_activity.audit, "record", AsyncMock())
    writer = AsyncMock()
    monkeypatch.setattr(task_activity, "record_task_completion_activity", writer)
    event = EventEnvelope(
        event_id=uuid4(),
        event_type="tasks.task.completed",
        schema_version=3,
        tenant_id=uuid4(),
        producer="tasks",
        occurred_at=now,
        payload={
            "task_id": str(uuid4()),
            "title": "Тест",
            "actor_id": str(uuid4()),
            "completed_at": now.isoformat(),
            "interaction_version": str(version),
            "rule_id": str(identifier),
        },
    )
    await task_activity.handle_task_completion(None, event)
    assert (
        get.await_args.args[1] == event.tenant_id and get.await_args.args[2].rule_id == identifier
    )
    writer.assert_not_awaited()


@pytest.mark.parametrize("role,status", [(None, 401), ("member", 403), ("owner", 200)])
async def test_named_route_checks_tenant_before_journal(monkeypatch, role, status):
    from fastapi import FastAPI
    from httpx import ASGITransport, AsyncClient

    from app.api.v1.deps import get_core_verified_tenant_context, get_tenant_db_session
    from app.api.v1.endpoints import product_interactions as api

    app = FastAPI()
    app.include_router(api.task_rules_router)
    context = TenantContext(uuid4(), uuid4(), role or "member")
    if role:
        app.dependency_overrides[get_core_verified_tenant_context] = lambda: context
    app.dependency_overrides[get_tenant_db_session] = lambda: None
    get = AsyncMock(return_value=interactions.InteractionState())
    monkeypatch.setattr(api.interactions, "get_state", get)
    info = AsyncMock(return_value=interactions.InteractionInfo(available=True))
    monkeypatch.setattr(api.interactions, "get_info", info)
    identifier = uuid4()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get(
            f"/organizations/current/automations/task-completion-activity/rules/{identifier}"
        )
    assert response.status_code == status
    if status == 200:
        assert (
            get.await_args.args[1] == context.tenant_id
            and get.await_args.args[2].rule_id == identifier
        )
    else:
        info.assert_not_awaited()
