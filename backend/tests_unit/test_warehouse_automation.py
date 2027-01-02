"""Складское взаимодействие: факты, границы продуктов, конфигурация и получатель."""

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from fastapi import FastAPI, HTTPException
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError
from sqlalchemy.dialects import postgresql

from app.api.v1.deps import get_core_verified_tenant_context, get_tenant_db_session
from app.api.v1.endpoints import product_interactions as api
from app.core.tenant import TenantContext
from app.modules.activities import service as activities
from app.modules.activities.contracts import WarehouseDocumentActivity
from app.modules.activities.models import Activity
from app.modules.events.errors import DeliveryDeferred
from app.modules.events.schemas import EventEnvelope
from app.modules.product_registry import interactions
from app.modules.relationships import snapshots
from app.modules.relationships.schemas import EntityReference
from app.modules.warehouse import events
from app.platform_core.automations import warehouse_activity

PROFILE = interactions.WAREHOUSE_PROFILE


def reference(kind="company"):
    return EntityReference(product_code="crm", entity_type=kind, entity_id=uuid4())


def fact(operation="posted"):
    return events.WarehouseDocumentFact(
        document_id=uuid4(),
        number="Приход 123",
        operation=operation,
        document_kind="receipt",
        actor_id=uuid4(),
        happened_at=datetime.now(UTC),
        interaction_version=uuid4(),
        reversal_id=uuid4() if operation == "reversed" else None,
        targets=[reference(), reference("deal")],
    )


@pytest.mark.parametrize("operation", ["posted", "reversed"])
async def test_publisher_keeps_snapshot_and_actual_actor(monkeypatch, operation):
    value = fact(operation)
    state = interactions.InteractionState(
        enabled=True, version=value.interaction_version, enabled_at=value.happened_at
    )
    monkeypatch.setattr(events, "get_state", AsyncMock(return_value=state))
    snapshot = AsyncMock(return_value=value.targets)
    monkeypatch.setattr(events, "outgoing_target_snapshot", snapshot)
    publish = AsyncMock(return_value=uuid4())
    monkeypatch.setattr(events, "publish_event", publish)
    session = SimpleNamespace(commit=AsyncMock())
    context = TenantContext(uuid4(), value.actor_id, "owner")
    document = SimpleNamespace(
        id=value.document_id,
        number=value.number,
        kind="receipt",
        posted_at=value.happened_at,
        posted_by=uuid4(),
    )
    await events.publish_document_change(session, context, document, operation, value.reversal_id)
    sent = publish.await_args.kwargs
    assert sent["schema_version"] == 2 and sent["tenant_id"] == context.tenant_id
    checked = events.WarehouseDocumentFact.model_validate(sent["payload"])
    assert checked.actor_id == context.user_id and checked.targets == value.targets
    assert checked.document_id == document.id and checked.reversal_id == value.reversal_id
    assert snapshot.await_args.args[1] == context.tenant_id
    session.commit.assert_not_awaited()


async def test_disabled_publisher_keeps_old_id_only_contract(monkeypatch):
    monkeypatch.setattr(
        events, "get_state", AsyncMock(return_value=interactions.InteractionState())
    )
    snapshot = AsyncMock()
    monkeypatch.setattr(events, "outgoing_target_snapshot", snapshot)
    publish = AsyncMock()
    monkeypatch.setattr(events, "publish_event", publish)
    identifier = uuid4()
    await events.publish_document_change(
        None, TenantContext(uuid4(), uuid4(), "owner"), SimpleNamespace(id=identifier), "posted"
    )
    assert publish.await_args.kwargs["payload"] == {"entity_id": str(identifier)}
    assert "schema_version" not in publish.await_args.kwargs
    snapshot.assert_not_awaited()


@pytest.mark.parametrize(
    "change",
    [
        {"operation": "other"},
        {"number": ""},
        {"number": "x" * 41},
        {"document_kind": "reversal"},
        {"operation": "reversed", "reversal_id": None},
        {"operation": "posted", "reversal_id": uuid4()},
        {"targets": [reference("contact")]},
        {"targets": [reference("lead")]},
        {
            "targets": [
                EntityReference(product_code="tasks", entity_type="company", entity_id=uuid4())
            ]
        },
        {"extra": "no"},
    ],
)
def test_invalid_fact_is_rejected(change):
    with pytest.raises(ValidationError):
        events.WarehouseDocumentFact.model_validate({**fact().model_dump(), **change})


@pytest.mark.parametrize("operation", ["posted", "reversed"])
@pytest.mark.parametrize("schema", [2, 3])
@pytest.mark.parametrize("outcome", ["created", "conditions", "version", "unavailable", "missing"])
async def test_receiver_uses_frozen_fact_and_explicit_targets(
    monkeypatch, operation, outcome, schema
):
    value = fact(operation)
    if schema == 3:
        value = value.model_copy(update={"rule_id": uuid4()})
    state = interactions.InteractionState(
        enabled=True,
        version=value.interaction_version,
        enabled_at=value.happened_at,
        designer={"draft": PROFILE.definition()},
    )
    state.designer.published = PROFILE.definition().model_copy(update={"targets": ["company"]})
    if outcome == "conditions":
        state.designer.published.title_contains = "Не подходит"
    if outcome == "version":
        state.version = uuid4()
    monkeypatch.setattr(warehouse_activity, "get_state", AsyncMock(return_value=state))
    monkeypatch.setattr(
        warehouse_activity,
        "ensure_product_active",
        AsyncMock(side_effect=HTTPException(409) if outcome == "unavailable" else None),
    )
    writer = AsyncMock(return_value=[] if outcome == "missing" else [uuid4(), uuid4()])
    monkeypatch.setattr(warehouse_activity, "record_warehouse_document_activity", writer)
    audit = AsyncMock()
    monkeypatch.setattr(warehouse_activity.audit, "record", audit)
    event = EventEnvelope(
        event_id=uuid4(),
        event_type=events.POSTED if operation == "posted" else events.REVERSED,
        schema_version=schema,
        tenant_id=uuid4(),
        producer="warehouse",
        occurred_at=value.happened_at,
        payload=value.model_dump(mode="json"),
    )
    session = SimpleNamespace(commit=AsyncMock())
    if outcome == "unavailable":
        with pytest.raises(DeliveryDeferred):
            await warehouse_activity.handle_warehouse_document(session, event)
        writer.assert_not_awaited()
        audit.assert_not_awaited()
        return
    await warehouse_activity.handle_warehouse_document(session, event)
    details = audit.await_args.kwargs["details"]
    if outcome in {"created", "missing"}:
        command = writer.await_args.args[2]
        assert command.targets == [value.targets[0]] and command.actor_id == value.actor_id
        assert command.number == value.number and command.operation == operation
    else:
        writer.assert_not_awaited()
    assert details["code"] == (
        interactions.rule_profile(PROFILE, value.rule_id).code if value.rule_id else PROFILE.code
    ) and details["outcome"] == ("created" if outcome == "created" else "skipped")
    session.commit.assert_not_awaited()


async def test_snapshot_filters_tenant_policy_and_deleted_links(monkeypatch):
    source = EntityReference(product_code="warehouse", entity_type="document", entity_id=uuid4())
    tenant = uuid4()
    identifier = uuid4()
    row = SimpleNamespace(target_product="crm", target_type="company", target_id=identifier)
    session = SimpleNamespace(scalars=AsyncMock(return_value=[row, row]))
    monkeypatch.setattr(
        snapshots,
        "get_definition",
        lambda code: SimpleNamespace(
            storage="generic", source_product="warehouse", source_type="document"
        ),
    )
    result = await snapshots.outgoing_target_snapshot(
        session, tenant, source, ("warehouse.document_company",)
    )
    assert len(result) == 1 and result[0].entity_id == identifier
    compiled = session.scalars.await_args.args[0].compile(dialect=postgresql.dialect())
    assert tenant in compiled.params.values() and source.entity_id in compiled.params.values()
    assert "target_deleted_at IS NULL" in str(compiled) and "is_enabled IS true" in str(compiled)
    assert "FOR SHARE OF product_relationships" in str(compiled)


@pytest.mark.parametrize("all_available", [False, True])
async def test_crm_writer_records_each_available_target_once(monkeypatch, all_available):
    targets = [reference(), reference(), reference("deal")]
    command = WarehouseDocumentActivity(
        source_event_id=uuid4(),
        document_id=uuid4(),
        number="1",
        operation="posted",
        actor_id=uuid4(),
        happened_at=datetime.now(UTC),
        targets=[*targets, targets[0]],
    )
    session = SimpleNamespace(
        scalar=AsyncMock(
            side_effect=[SimpleNamespace(archived_at=None)] * 3
            if all_available
            else [
                SimpleNamespace(archived_at=None),
                SimpleNamespace(archived_at=datetime.now(UTC)),
                None,
            ]
        ),
        add=Mock(),
        flush=AsyncMock(),
        commit=AsyncMock(),
    )
    session.add.side_effect = lambda row: setattr(row, "id", uuid4())
    monkeypatch.setattr(activities, "_author_name", AsyncMock(return_value="Автор"))
    monkeypatch.setattr(activities.audit_service, "record", AsyncMock())
    tenant = uuid4()
    result = await activities.record_warehouse_document_activity(session, tenant, command)
    assert len(result) == (3 if all_available else 1)
    activity = session.add.call_args.args[0]
    assert (
        isinstance(activity, Activity)
        and activity.tenant_id == tenant
        and activity.author_id == command.actor_id
    )
    assert "Проведён" in activity.description
    assert session.scalar.await_count == 3
    session.commit.assert_not_awaited()


@pytest.mark.parametrize(
    "role,status", [(None, 401), ("member", 403), ("owner", 200), ("admin", 200)]
)
async def test_warehouse_route_uses_its_own_profile(monkeypatch, role, status):
    app = FastAPI()
    app.include_router(api.warehouse_router)
    context = TenantContext(uuid4(), uuid4(), role or "member")
    if role:
        app.dependency_overrides[get_core_verified_tenant_context] = lambda: context
    app.dependency_overrides[get_tenant_db_session] = lambda: None
    get = AsyncMock(return_value=interactions.InteractionInfo(available=True))
    monkeypatch.setattr(api.interactions, "get_info", get)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get(
            "/organizations/current/automations/warehouse-document-activity"
        )
    assert response.status_code == status
    if status == 200:
        get.assert_awaited_once_with(None, context.tenant_id, PROFILE)
    else:
        get.assert_not_awaited()


async def test_profile_defaults_and_storage_are_separate():
    tenant = uuid4()
    context = TenantContext(tenant, uuid4(), "owner")
    session = SimpleNamespace(get=AsyncMock(return_value=None), add=Mock())
    state = await interactions.get_state(session, tenant, PROFILE)
    assert not state.enabled and state.designer.draft.trigger == "warehouse.document.changed"
    session.get.assert_awaited_with(interactions.TenantProductConfiguration, (tenant, "warehouse"))
    await interactions.write_state(session, context, state, PROFILE)
    row = session.add.call_args.args[0]
    namespace = interactions.platform_namespace(row.configuration)
    assert row.product_code == "warehouse" and set(namespace) == {PROFILE.code}
    assert namespace[PROFILE.code]["designer"]["draft"]["targets"] == ["company", "deal"]


async def test_warehouse_preview_rejects_task_definition():
    app = FastAPI()
    app.include_router(api.warehouse_router)
    context = TenantContext(uuid4(), uuid4(), "owner")
    app.dependency_overrides[get_core_verified_tenant_context] = lambda: context
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(
            "/organizations/current/automations/warehouse-document-activity/preview",
            json={"definition": {}, "title": "1", "links": ["company"]},
        )
    assert response.status_code == 422


@pytest.mark.parametrize(
    "change",
    [
        {"action": "crm.record_task_completion_activity"},
        {"targets": ["contact"]},
        {"required_link": "lead"},
        {
            "schema_version": 2,
            "conditions": {
                "kind": "group",
                "operator": "and",
                "items": [{"kind": "has_link", "value": "contact"}],
            },
        },
    ],
)
def test_warehouse_definition_rejects_foreign_actions_and_targets(change):
    from app.platform_core.automations.designer_contracts import ProcessDefinition

    with pytest.raises(ValidationError):
        ProcessDefinition.model_validate({**PROFILE.definition().model_dump(), **change})


@pytest.fixture(autouse=True)
def no_additional_rules(monkeypatch):
    monkeypatch.setattr(events, "list_rule_states", AsyncMock(return_value=[]))
