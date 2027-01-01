"""Лента задач: контракты, изоляция, идемпотентность и транзакционные границы."""

import importlib.util
from datetime import UTC, date, datetime
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy.dialects import postgresql

from app.core.schemas import ListQuery
from app.core.tenant import TenantContext
from app.modules.product_registry import service as product_service
from app.modules.product_registry.schemas import ProductAccessResponse
from app.modules.tasks import projects, service, timeline
from app.modules.tasks.errors import TaskNotFoundError
from app.modules.tasks.models import Task
from app.modules.tasks.schemas import TaskUpdate
from app.modules.tasks.timeline_models import TaskTimelineEntry
from app.modules.tasks.timeline_schemas import TaskMessageCreate
from app.platform_core.product_registry.manifests import TASKS_MANIFEST


@pytest.mark.parametrize("body", ["", " \n ", "x" * 4001])
def test_message_body_validation(body):
    with pytest.raises(ValidationError):
        TaskMessageCreate(client_message_id=uuid4(), body=body)


@pytest.mark.parametrize(
    "extra", [{"author_id": str(uuid4())}, {"tenant_id": str(uuid4())}, {"kind": "event"}]
)
def test_message_identity_and_kind_cannot_be_chosen(extra):
    with pytest.raises(ValidationError):
        TaskMessageCreate.model_validate(
            {"body": "Привет", "client_message_id": str(uuid4()), **extra}
        )


@pytest.fixture
def state(monkeypatch):
    context = TenantContext(
        tenant_id=uuid4(), user_id=uuid4(), role_code="member", user_name="Участник"
    )
    task = Task(
        id=uuid4(), tenant_id=context.tenant_id, status="open", title="Задача", archived_at=None
    )
    session = SimpleNamespace(
        scalar=AsyncMock(),
        scalars=AsyncMock(),
        add=Mock(),
        flush=AsyncMock(),
        commit=AsyncMock(),
        refresh=AsyncMock(),
    )
    audit = AsyncMock()
    monkeypatch.setattr(timeline.audit_service, "record", audit)
    monkeypatch.setattr(timeline.attention, "summaries", AsyncMock(return_value={}))
    return SimpleNamespace(context=context, task=task, session=session, audit=audit)


def entry(state, position=1, **values):
    return SimpleNamespace(
        id=uuid4(),
        task_id=state.task.id,
        position=position,
        kind="message",
        author_id=state.context.user_id,
        author_name="Участник",
        body="Привет",
        client_message_id=uuid4(),
        event_code=None,
        event_data={},
        created_at=datetime.now(UTC),
        **values,
    )


async def test_missing_or_foreign_task_stops_before_reading_timeline(state):
    state.session.scalar.return_value = None
    with pytest.raises(TaskNotFoundError):
        await timeline.list_entries(state.session, state.context, state.task.id)
    state.session.scalars.assert_not_awaited()
    statement = state.session.scalar.call_args.args[0].compile(dialect=postgresql.dialect())
    assert set(statement.params.values()) == {state.context.tenant_id, state.task.id}


async def test_idempotent_retry_uses_actor_task_tenant_and_lock(state):
    saved = entry(state)
    data = TaskMessageCreate(client_message_id=saved.client_message_id, body="  Привет  ")
    state.session.scalar.side_effect = [state.task, saved]
    result = await timeline.send_message(state.session, state.context, state.task.id, data)
    assert result is saved
    state.session.add.assert_not_called()
    state.session.commit.assert_not_awaited()
    lock, lookup = [
        call.args[0].compile(dialect=postgresql.dialect())
        for call in state.session.scalar.call_args_list
    ]
    assert "FOR UPDATE" in str(lock)
    assert {
        state.context.tenant_id,
        state.task.id,
        state.context.user_id,
        saved.client_message_id,
    } == set(lookup.params.values())


async def test_same_id_with_changed_body_is_conflict(state):
    state.session.scalar.side_effect = [state.task, entry(state)]
    with pytest.raises(HTTPException) as error:
        await timeline.send_message(
            state.session,
            state.context,
            state.task.id,
            TaskMessageCreate(client_message_id=uuid4(), body="Другой текст"),
        )
    assert error.value.status_code == 409
    state.session.commit.assert_not_awaited()


async def test_new_message_author_and_audit_have_no_client_identity_or_body(state):
    state.session.scalar.side_effect = [state.task, None]
    data = TaskMessageCreate(client_message_id=uuid4(), body="Сообщение")
    saved = await timeline.send_message(state.session, state.context, state.task.id, data)
    assert saved.author_id == state.context.user_id
    assert saved.author_name == "Участник"
    assert saved.tenant_id == state.context.tenant_id and saved.task_id == state.task.id
    assert saved.kind == "message" and saved.event_code is None
    assert "body" not in state.audit.call_args.kwargs["details"]
    state.session.commit.assert_awaited_once()


async def test_archived_task_rejects_new_message(state, monkeypatch):
    state.session.scalar.side_effect = [state.task, None]
    guard = Mock(side_effect=RuntimeError("archived"))
    monkeypatch.setattr(timeline, "ensure_entity_active", guard)
    with pytest.raises(RuntimeError, match="archived"):
        await timeline.send_message(
            state.session,
            state.context,
            state.task.id,
            TaskMessageCreate(client_message_id=uuid4(), body="Сообщение"),
        )
    state.session.add.assert_not_called()
    state.session.commit.assert_not_awaited()


async def test_initial_page_is_chronological_and_has_older_cursor(state):
    state.session.scalar.return_value = state.task
    state.session.scalars.return_value = [entry(state, position=value) for value in (8, 7, 6)]
    result = await timeline.list_entries(state.session, state.context, state.task.id, limit=2)
    assert [item.position for item in result.items] == [7, 8]
    assert result.has_more and result.can_send
    statement = state.session.scalars.call_args.args[0].compile(dialect=postgresql.dialect())
    assert "position DESC" in str(statement)
    assert state.context.tenant_id in statement.params.values()


async def test_forward_page_preserves_order_and_filters_context(state):
    state.session.scalar.return_value = state.task
    state.session.scalars.return_value = [entry(state, position=9)]
    result = await timeline.list_entries(state.session, state.context, state.task.id, after=8)
    assert result.items[0].position == 9 and not result.has_more
    statement = state.session.scalars.call_args.args[0].compile(dialect=postgresql.dialect())
    assert "position >" in str(statement) and "position ASC" in str(statement)
    assert {state.context.tenant_id, state.task.id, 8} <= set(statement.params.values())


async def test_both_cursor_directions_rejected(state):
    with pytest.raises(HTTPException) as error:
        await timeline.list_entries(state.session, state.context, state.task.id, before=5, after=2)
    assert error.value.status_code == 422


def test_event_redacts_descriptions_and_unknown_fields(state):
    state.task.description = "Прежнее описание"
    state.task.due_date = date(2027, 1, 1)
    data = timeline.changed_fields(
        state.task,
        {
            "description": "Новое описание",
            "due_date": date(2027, 1, 2),
            "status": "open",
            "password": "never",
        },
    )
    assert data["fields"] == ["description", "due_date"]
    assert data["changes"] == {"due_date": {"before": "2027-01-01", "after": "2027-01-02"}}
    assert "описание" not in str(data) and "never" not in str(data)


def test_event_does_not_commit_own_transaction(state):
    timeline.record_event(
        state.session, state.context, state.task.id, "task.updated", {"fields": ["description"]}
    )
    saved = state.session.add.call_args.args[0]
    assert isinstance(saved, TaskTimelineEntry)
    assert saved.author_id == state.context.user_id and saved.kind == "event"
    assert saved.body is None and saved.client_message_id is None
    state.session.commit.assert_not_called()


async def test_task_update_records_transition_before_single_commit(state, monkeypatch):
    task_row = (state.task, None, None, None, None, None, None, None, [], [], [])
    monkeypatch.setattr(service, "get_task", AsyncMock(return_value=task_row))
    monkeypatch.setattr(service, "lock_task_for_lifecycle", AsyncMock())
    monkeypatch.setattr(service, "_validate_refs", AsyncMock())
    publish = AsyncMock()
    monkeypatch.setattr(service, "publish_task_completion", publish)
    await service.update_task(
        state.session, state.context, state.task.id, TaskUpdate(status="done")
    )
    saved = state.session.add.call_args.args[0]
    assert saved.event_data["changes"]["status"] == {"before": "open", "after": "done"}
    assert saved.author_id == state.context.user_id
    assert state.task.status == "done" and state.task.completed_at is not None
    publish.assert_awaited_once()
    state.session.commit.assert_awaited_once()


async def test_project_catalog_queries_only_current_organization(state):
    state.session.scalar.return_value = 0
    state.session.execute = AsyncMock(return_value=SimpleNamespace(all=lambda: []))
    rows, total = await projects.list_projects(
        state.session, state.context.tenant_id, ListQuery(limit=10), None
    )
    assert rows == [] and total == 0
    statement = state.session.execute.call_args.args[0].compile(dialect=postgresql.dialect())
    assert "tasks.project_id = projects.id" in str(statement)
    assert list(statement.params.values()).count(state.context.tenant_id) == 2


def test_migration_adds_one_table_and_no_reconstructed_history():
    source = Path(__file__).parents[1] / "migrations_tenant/versions/0006_task_timeline.py"
    spec = importlib.util.spec_from_file_location("timeline_migration", source)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    buffer = StringIO()
    context = MigrationContext.configure(
        url="postgresql://", opts={"as_sql": True, "output_buffer": buffer}
    )
    with Operations.context(context):
        module.upgrade()
    sql = buffer.getvalue()
    assert sql.count("CREATE TABLE") == 1
    assert "REFERENCES tasks (tenant_id, id) ON DELETE CASCADE" in sql
    assert "UNIQUE (tenant_id, task_id, author_id, client_message_id)" in sql
    assert "INSERT INTO" not in sql and "UPDATE " not in sql
    assert module.down_revision == "tasks_0001"


@pytest.mark.parametrize("available", [True, False])
async def test_workspace_capabilities_follow_product_availability(state, monkeypatch, available):
    monkeypatch.setattr(product_service, "list_product_manifests", lambda: [TASKS_MANIFEST])
    monkeypatch.setattr(
        product_service,
        "get_product_access",
        AsyncMock(
            return_value=ProductAccessResponse(
                product_code="tasks",
                available=available,
                permissions=["task.view"] if available else [],
            )
        ),
    )
    result = await product_service.list_participant_products(None, state.context)
    assert result[0].capabilities == (list(TASKS_MANIFEST.capabilities) if available else [])


async def test_nullable_participant_update_keeps_existing_semantics(state, monkeypatch):
    task_row = (state.task, None, None, None, None, None, None, None, [], [], [])
    monkeypatch.setattr(service, "get_task", AsyncMock(return_value=task_row))
    monkeypatch.setattr(service, "lock_task_for_lifecycle", AsyncMock())
    monkeypatch.setattr(service, "_validate_refs", AsyncMock())
    await service.update_task(
        state.session, state.context, state.task.id, TaskUpdate(helper_ids=None)
    )
    state.session.add.assert_not_called()
    state.session.commit.assert_awaited_once()
