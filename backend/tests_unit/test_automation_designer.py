"""Конструктор утверждённого процесса без подключения к базам."""

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy.dialects import postgresql

from app.core.tenant import TenantContext
from app.modules.events.schemas import EventEnvelope
from app.modules.product_registry import interactions
from app.modules.tasks.contracts import TaskCompletedFact
from app.platform_core.automations import designer, task_activity
from app.platform_core.automations.designer_contracts import (
    DraftUpdate,
    PreviewRequest,
    ProcessDefinition,
    PublishDraft,
    preview,
)


@pytest.mark.parametrize(
    "change",
    [
        {"schema_version": True},
        {"schema_version": "1"},
        {"schema_version": 3},
        {"trigger": "arbitrary"},
        {"action": "python.eval"},
        {"script": "text"},
        {"targets": []},
        {"targets": ["company", "company"]},
        {"targets": ["users"]},
        {"name": " "},
        {"title_contains": "x" * 101},
    ],
)
def test_untrusted_definition_rejected(change):
    with pytest.raises(ValidationError):
        ProcessDefinition.model_validate(change)


def test_preview_is_literal_and_has_no_business_effect():
    definition = ProcessDefinition(
        title_contains="ПРЕДЛОЖЕНИЕ", required_link="company", targets=["deal"]
    )
    assert (
        preview(
            PreviewRequest(
                definition=definition, title="Подготовить предложение", links=["company", "deal"]
            )
        )["would_create_activity"]
        is True
    )
    assert not preview(
        PreviewRequest(definition=definition, title="Подготовить предложение", links=["deal"])
    )["conditions_match"]

    assert not preview(
        PreviewRequest(
            definition=ProcessDefinition(title_contains=".*"),
            title="Любая задача",
            links=["company"],
        )
    )["conditions_match"]


def group(operator, *items):
    return {"kind": "group", "operator": operator, "items": list(items)}


def title_condition(value):
    return {"kind": "title_contains", "value": value}


def link_condition(value):
    return {"kind": "has_link", "value": value}


@pytest.mark.parametrize("title", ["Предложение", "Договор", "Другая задача", ".*"])
@pytest.mark.parametrize("links", [[], ["company"], ["deal"], ["company", "deal"]])
def test_nested_boolean_conditions_match_their_truth_table(title, links):
    # (Предложение И компания) ИЛИ (Договор И сделка).
    tree = group(
        "or",
        group("and", title_condition("предложение"), link_condition("company")),
        group("and", title_condition("договор"), link_condition("deal")),
    )
    definition = ProcessDefinition(schema_version=2, conditions=tree)
    expected = ("предложение" in title.casefold() and "company" in links) or (
        "договор" in title.casefold() and "deal" in links
    )
    assert (
        preview(PreviewRequest(definition=definition, title=title, links=links))["conditions_match"]
        == expected
    )


@pytest.mark.parametrize(
    "tree",
    [
        group("and"),
        group("or"),
        group("xor", title_condition("x")),
        group("and", {"kind": "script", "value": "text"}),
        group("and", title_condition(" ")),
        group("and", title_condition("x" * 101)),
        group("and", link_condition("user")),
        group("and", group("or", group("and", group("or", title_condition("x"))))),
        group("and", *[title_condition(str(i)) for i in range(13)]),
        group(
            "or",
            group("and", *[title_condition(str(i)) for i in range(7)]),
            group("and", *[title_condition(str(i)) for i in range(6)]),
        ),
        group("or", *[group("and", group("and", title_condition(str(i)))) for i in range(9)]),
    ],
)
def test_invalid_or_unbounded_condition_tree_is_rejected(tree):
    with pytest.raises(ValidationError):
        ProcessDefinition(schema_version=2, conditions=tree)


def test_conditions_require_explicit_new_schema_and_no_ambiguous_legacy_fields():
    tree = group("and", title_condition("x"))
    for data in (
        {"conditions": tree},
        {"schema_version": 2, "conditions": tree, "title_contains": "y"},
        {"schema_version": 2, "conditions": tree, "required_link": "deal"},
    ):
        with pytest.raises(ValidationError):
            ProcessDefinition.model_validate(data)
    assert preview(
        PreviewRequest(definition=ProcessDefinition(schema_version=2), title="x", links=["company"])
    )["would_create_activity"]


def test_three_group_levels_and_twelve_conditions_are_supported():
    tree = group("and", group("or", group("and", *[link_condition("company") for _ in range(12)])))
    assert preview(
        PreviewRequest(
            definition=ProcessDefinition(schema_version=2, conditions=tree),
            title="x",
            links=["company"],
        )
    )["conditions_match"]


def test_explanation_includes_all_branches_even_after_successful_or():
    definition = ProcessDefinition(
        schema_version=2,
        conditions=group(
            "or",
            title_condition("предложение"),
            group("and", link_condition("company"), link_condition("deal")),
        ),
    )
    result = preview(PreviewRequest(definition=definition, title="Предложение", links=["company"]))
    tree = result["explanation"]
    assert tree["matched"] and len(tree["items"]) == 2
    assert tree["items"][0]["matched"]
    assert not tree["items"][1]["matched"]
    assert [item["matched"] for item in tree["items"][1]["items"]] == [True, False]


def test_explanation_preserves_legacy_conditions_without_copying_source_text():
    import json

    source = "Секретные сведения клиента"
    result = preview(
        PreviewRequest(
            definition=ProcessDefinition(title_contains="клиента", required_link="deal"),
            title=source,
            links=["company"],
        )
    )
    assert not result["conditions_match"]
    assert [item["matched"] for item in result["explanation"]["items"]] == [True, False]
    assert source not in json.dumps(result, ensure_ascii=False)


def test_empty_conditions_explain_unconditional_match():
    result = preview(PreviewRequest(definition=ProcessDefinition(), title="1"))
    assert result["explanation"]["matched"]
    assert result["explanation"]["items"] == []


@pytest.fixture
def state(monkeypatch):
    box = {"state": interactions.InteractionState()}
    session = SimpleNamespace(
        get=AsyncMock(), scalar=AsyncMock(), scalars=AsyncMock(), commit=AsyncMock()
    )
    context = TenantContext(uuid4(), uuid4(), "owner")
    monkeypatch.setattr(
        designer.interactions, "get_state", AsyncMock(side_effect=lambda *args: box["state"])
    )

    async def write(*args):
        box["state"] = args[2]

    writer = AsyncMock(side_effect=write)
    monkeypatch.setattr(designer.interactions, "write_state", writer)
    monkeypatch.setattr(
        designer.interactions,
        "get_info",
        AsyncMock(
            side_effect=lambda *args: interactions.InteractionInfo(
                **box["state"].model_dump(), available=True
            )
        ),
    )
    monkeypatch.setattr(
        designer.products,
        "_lock_tenant_installations",
        AsyncMock(return_value={"tasks": object(), "warehouse": object()}),
    )
    available = AsyncMock()
    monkeypatch.setattr(designer.products, "ensure_product_active", available)
    audit = AsyncMock()
    monkeypatch.setattr(designer.audit, "record", audit)
    return session, context, box, writer, available, audit


async def test_draft_does_not_change_live_rule_or_enable_process(state):
    session, context, box, _, available, _ = state
    initial = box["state"].version
    result = await designer.save_draft(
        session,
        context,
        DraftUpdate(
            expected_draft_version=0, definition=ProcessDefinition(title_contains="Важное")
        ),
    )
    assert result.designer.draft_version == 1 and result.designer.draft.title_contains == "Важное"
    assert result.version == initial and result.designer.published is None and not result.enabled
    available.assert_not_awaited()
    with pytest.raises(HTTPException) as error:
        await designer.save_draft(
            session, context, DraftUpdate(expected_draft_version=0, definition=ProcessDefinition())
        )
    assert error.value.status_code == 409


async def test_publish_records_immutable_snapshot_and_preserves_enabled_state(state):
    session, context, box, _, available, audit = state
    await designer.save_draft(
        session,
        context,
        DraftUpdate(expected_draft_version=0, definition=ProcessDefinition(targets=["company"])),
    )
    result = await designer.publish_draft(
        session,
        context,
        PublishDraft(expected_draft_version=1, expected_configuration_version=None),
    )
    assert result.version == result.designer.published_revision
    assert not result.enabled and result.designer.published.targets == ["company"]
    details = audit.call_args.kwargs["details"]
    assert details["definition"]["targets"] == ["company"]
    await designer.save_draft(
        session,
        context,
        DraftUpdate(expected_draft_version=1, definition=ProcessDefinition(targets=["deal"])),
    )
    assert box["state"].designer.published.targets == ["company"]
    assert details["definition"]["targets"] == ["company"]
    assert available.await_count == 2


async def test_changed_configuration_blocks_publish(state):
    session, context, _, writer, _, _ = state
    with pytest.raises(HTTPException) as error:
        await designer.publish_draft(
            session,
            context,
            PublishDraft(expected_draft_version=0, expected_configuration_version=uuid4()),
        )
    assert error.value.status_code == 409
    writer.assert_not_awaited()
    session.commit.assert_not_awaited()


async def test_product_unavailable_and_member_permissions_are_checked(state):
    session, context, _, writer, available, _ = state
    available.side_effect = HTTPException(409, "Продукт отключён")
    with pytest.raises(HTTPException):
        await designer.publish_draft(
            session,
            context,
            PublishDraft(expected_draft_version=0, expected_configuration_version=None),
        )
    member = TenantContext(context.tenant_id, context.user_id, "member")
    with pytest.raises(HTTPException) as error:
        await designer.save_draft(
            session, member, DraftUpdate(expected_draft_version=0, definition=ProcessDefinition())
        )
    assert error.value.status_code == 403
    writer.assert_not_awaited()
    session.commit.assert_not_awaited()


async def test_audit_failure_never_commits_partial_publication(state):
    session, context, _, _, _, audit = state
    audit.side_effect = RuntimeError("Ошибка записи")
    with pytest.raises(RuntimeError):
        await designer.publish_draft(
            session,
            context,
            PublishDraft(expected_draft_version=0, expected_configuration_version=None),
        )
    session.commit.assert_not_awaited()


async def test_uninstalled_product_cannot_save_draft(state, monkeypatch):
    session, context, _, writer, _, _ = state
    monkeypatch.setattr(designer.products, "_lock_tenant_installations", AsyncMock(return_value={}))
    with pytest.raises(HTTPException) as error:
        await designer.save_draft(
            session, context, DraftUpdate(expected_draft_version=0, definition=ProcessDefinition())
        )
    assert error.value.status_code == 409
    writer.assert_not_awaited()
    session.commit.assert_not_awaited()


async def test_history_is_paged_and_scoped_to_organization_and_process(state):
    session, context, _, _, _, _ = state
    session.scalar.return_value = 1
    session.scalars.return_value = [
        SimpleNamespace(
            id=uuid4(),
            actor_id=context.user_id,
            created_at=datetime.now(UTC),
            details={"revision_id": str(uuid4()), "definition": ProcessDefinition().model_dump()},
        )
    ]
    result = await designer.history(session, context.tenant_id, 10, 20)
    assert result["total"] == 1
    statement = session.scalars.call_args.args[0].compile(dialect=postgresql.dialect())
    assert {
        context.tenant_id,
        designer.PUBLISHED_ACTION,
        interactions.INTERACTION_CODE,
        10,
        20,
    } <= set(statement.params.values())


async def test_foreign_trace_is_not_read(state, monkeypatch):
    session, context, _, _, _, _ = state
    scoped = AsyncMock(return_value=None)
    monkeypatch.setattr(designer.monitoring, "scoped_delivery", scoped)
    with pytest.raises(HTTPException) as error:
        await designer.trace(session, context.tenant_id, uuid4())
    assert error.value.status_code == 404
    session.scalar.assert_not_awaited()


@pytest.mark.parametrize(
    "title,targets,created",
    [("Обычная задача", ["company"], False), ("Важное предложение", ["deal"], True)],
)
@pytest.mark.parametrize("schema", [1, 2])
async def test_runtime_uses_published_conditions_and_selected_targets(
    monkeypatch, title, targets, created, schema
):
    fact = TaskCompletedFact(
        task_id=uuid4(),
        title=title,
        actor_id=uuid4(),
        completed_at=datetime.now(UTC),
        interaction_version=uuid4(),
        company_id=uuid4(),
        deal_id=uuid4(),
    )
    event = EventEnvelope(
        event_id=uuid4(),
        event_type="tasks.task.completed",
        schema_version=2,
        tenant_id=uuid4(),
        producer="tasks",
        occurred_at=fact.completed_at,
        payload=fact.model_dump(mode="json"),
    )
    setting = interactions.InteractionState(
        enabled=True, version=fact.interaction_version, enabled_at=fact.completed_at
    )
    setting.designer.published = (
        ProcessDefinition(title_contains="Важное", targets=targets)
        if schema == 1
        else ProcessDefinition(
            schema_version=2,
            targets=targets,
            conditions=group(
                "or", group("and", title_condition("Важное"), link_condition("company"))
            ),
        )
    )
    setting.designer.published_revision = uuid4()
    monkeypatch.setattr(task_activity, "get_state", AsyncMock(return_value=setting))
    monkeypatch.setattr(task_activity, "ensure_product_active", AsyncMock())
    writer = AsyncMock(return_value=uuid4())
    monkeypatch.setattr(task_activity, "record_task_completion_activity", writer)
    audit = AsyncMock()
    monkeypatch.setattr(task_activity.audit, "record", audit)
    await task_activity.handle_task_completion(SimpleNamespace(), event)
    if created:
        command = writer.call_args.args[2]
        assert command.deal_id == fact.deal_id and command.company_id is None
        assert audit.call_args.kwargs["details"]["outcome"] == "created"
        assert audit.call_args.kwargs["details"]["explanation"]["matched"]
    else:
        writer.assert_not_awaited()
        assert audit.call_args.kwargs["details"]["reason"] == "conditions_not_met"
        assert not audit.call_args.kwargs["details"]["explanation"]["matched"]
