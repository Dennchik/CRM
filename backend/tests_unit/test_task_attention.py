"""Личные курсоры, границы организаций, упоминания и подготовленная миграция."""

import importlib.util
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
from sqlalchemy import select
from sqlalchemy.dialects import postgresql

from app.core.tenant import TenantContext
from app.modules.tasks import attention, discussion, timeline
from app.modules.tasks.models import Task
from app.modules.tasks.timeline_schemas import TaskAttention, TaskMessageCreate, TaskReadInput


@pytest.fixture
def state(monkeypatch):
    context = TenantContext(uuid4(), uuid4(), "member", "Автор")
    task = Task(id=uuid4(), tenant_id=context.tenant_id, archived_at=None)
    session = SimpleNamespace(
        scalar=AsyncMock(), execute=AsyncMock(), commit=AsyncMock(), flush=AsyncMock(), add=Mock()
    )
    monkeypatch.setattr(timeline, "require_task", AsyncMock(return_value=task))
    return SimpleNamespace(context=context, task=task, session=session)


@pytest.mark.parametrize("position", [0, -1, 2**63])
def test_invalid_read_position(position):
    with pytest.raises(ValidationError):
        TaskReadInput(position=position)


def test_cannot_choose_receipt_owner():
    with pytest.raises(ValidationError):
        TaskReadInput.model_validate({"position": 1, "user_id": str(uuid4())})


@pytest.mark.parametrize("mode", ["unread", "mentions"])
def test_filters_exclude_own_records_and_scope_cursor_to_reader_and_tenant(state, mode):
    statement = select(Task.id).where(
        attention.conversation_condition(state.context.tenant_id, state.context.user_id, mode)
    )
    compiled = statement.compile(dialect=postgresql.dialect())
    sql = str(compiled)
    assert "author_id !=" in sql and "position > coalesce" in sql
    assert "task_read_states.user_id" in sql and "task_read_states.tenant_id" in sql
    assert state.context.tenant_id in compiled.params.values()
    assert state.context.user_id in compiled.params.values()
    assert (" @> " in sql) == (mode == "mentions")


async def test_empty_list_does_not_query(state):
    assert await attention.summaries(state.session, state.context, []) == {}
    state.session.execute.assert_not_awaited()


async def test_summary_separates_count_and_cursor(state):
    state.session.execute.side_effect = [[(state.task.id, 4, 2)], [(state.task.id, 50)]]
    result = await attention.summaries(state.session, state.context, [state.task.id])
    assert result[state.task.id] == TaskAttention(read_position=50, unread_count=4, mention_count=2)
    compiled = state.session.execute.call_args_list[0].args[0].compile(dialect=postgresql.dialect())
    assert str(state.context.user_id) in str(compiled.params)


async def test_receipt_rejects_position_from_another_task_before_write(state):
    state.session.scalar.return_value = None
    with pytest.raises(HTTPException) as error:
        await attention.mark_read(state.session, state.context, state.task.id, 30)
    assert error.value.status_code == 422
    state.session.execute.assert_not_awaited()
    state.session.commit.assert_not_awaited()
    query = state.session.scalar.call_args.args[0].compile(dialect=postgresql.dialect())
    assert (
        state.task.id in query.params.values() and state.context.tenant_id in query.params.values()
    )


async def test_receipt_locks_task_and_cannot_move_cursor_backwards(state, monkeypatch):
    state.session.scalar.return_value = 30
    monkeypatch.setattr(
        attention,
        "summaries",
        AsyncMock(return_value={state.task.id: TaskAttention(read_position=40)}),
    )
    result = await attention.mark_read(state.session, state.context, state.task.id, 30)
    assert result.read_position == 40
    timeline.require_task.assert_awaited_once_with(
        state.session, state.context.tenant_id, state.task.id, lock=True
    )
    compiled = state.session.execute.call_args.args[0].compile(dialect=postgresql.dialect())
    assert "greatest(task_read_states.position, excluded.position)" in str(compiled)
    assert compiled.params["user_id"] == state.context.user_id
    state.session.commit.assert_awaited_once()


def test_mentions_are_bounded_and_unique():
    member = uuid4()
    for ids in ([member, member], [uuid4() for _ in range(21)]):
        with pytest.raises(ValidationError):
            TaskMessageCreate(body="Посмотри", client_message_id=uuid4(), mention_ids=ids)


async def test_mention_checks_active_organization_member_and_uses_server_name(state, monkeypatch):
    member = uuid4()
    state.session.scalar.return_value = None
    ensure = AsyncMock()
    monkeypatch.setattr(discussion.identity_directory, "ensure_active_members", ensure)
    monkeypatch.setattr(
        discussion.identity_directory, "get_user_names", AsyncMock(return_value={member: "Сотрудник"})
    )
    monkeypatch.setattr(timeline.audit_service, "record", AsyncMock())
    result = await timeline.send_message(
        state.session,
        state.context,
        state.task.id,
        TaskMessageCreate(body="Посмотри", client_message_id=uuid4(), mention_ids=[member]),
    )
    ensure.assert_awaited_once_with(state.context.tenant_id, [member])
    assert result.mentions == [{"user_id": str(member), "name": "Сотрудник"}]
    assert result.author_id == state.context.user_id
    state.session.commit.assert_awaited_once()


async def test_inactive_or_foreign_recipient_prevents_message_write(state, monkeypatch):
    state.session.scalar.return_value = None
    monkeypatch.setattr(
        discussion.identity_directory,
        "ensure_active_members",
        AsyncMock(side_effect=RuntimeError("denied")),
    )
    with pytest.raises(RuntimeError, match="denied"):
        await timeline.send_message(
            state.session,
            state.context,
            state.task.id,
            TaskMessageCreate(body="Текст", client_message_id=uuid4(), mention_ids=[uuid4()]),
        )
    state.session.add.assert_not_called()
    state.session.commit.assert_not_awaited()


async def test_same_retry_key_cannot_change_recipients(state):
    state.session.scalar.return_value = SimpleNamespace(
        body="Текст", mentions=[{"user_id": str(uuid4())}]
    )
    with pytest.raises(HTTPException) as error:
        await timeline.send_message(
            state.session,
            state.context,
            state.task.id,
            TaskMessageCreate(body="Текст", client_message_id=uuid4()),
        )
    assert error.value.status_code == 409
    state.session.commit.assert_not_awaited()


async def test_self_mention_rejected(state):
    state.session.scalar.return_value = None
    with pytest.raises(HTTPException) as error:
        await timeline.send_message(
            state.session,
            state.context,
            state.task.id,
            TaskMessageCreate(
                body="Текст", client_message_id=uuid4(), mention_ids=[state.context.user_id]
            ),
        )
    assert error.value.status_code == 422


def test_attention_migration_preserves_existing_messages_and_is_reversible():
    source = Path(__file__).parents[1] / "migrations_tenant/versions/0007_task_attention.py"
    spec = importlib.util.spec_from_file_location("attention_migration", source)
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
    assert "CREATE TABLE task_read_states" in sql and "ADD COLUMN mentions" in sql
    assert "DELETE FROM" not in sql and "UPDATE " not in sql and "DROP " not in sql
    assert module.down_revision == "tasks_0002"
    with Operations.context(context):
        module.downgrade()
    assert "DROP TABLE task_read_states" in buffer.getvalue()
