"""Изоляция проекта, сохранность задач, версии и самостоятельность его чата."""

import importlib.util
from datetime import UTC, datetime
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

from app.core import entity_lifecycle
from app.core.schemas import ListQuery
from app.core.tenant import TenantContext
from app.modules.tasks import (
    discussion_index,
    project_attention,
    project_timeline,
    projects,
    service,
)
from app.modules.tasks.models import Project, Task
from app.modules.tasks.project_schemas import ProjectCreate, ProjectUpdate
from app.modules.tasks.timeline_schemas import TaskMessageCreate, TaskTimelineEntryResponse


@pytest.fixture
def state(monkeypatch):
    context = TenantContext(uuid4(), uuid4(), "member", "Автор")
    project = Project(
        id=uuid4(),
        tenant_id=context.tenant_id,
        name="Проект",
        description=None,
        version=1,
        archived_at=None,
    )
    session = SimpleNamespace(
        scalar=AsyncMock(),
        scalars=AsyncMock(),
        execute=AsyncMock(),
        add=Mock(),
        commit=AsyncMock(),
        flush=AsyncMock(),
        refresh=AsyncMock(),
    )
    monkeypatch.setattr(projects.audit_service, "record", AsyncMock())
    monkeypatch.setattr(project_attention, "summaries", AsyncMock(return_value={}))
    return SimpleNamespace(context=context, project=project, session=session)


@pytest.mark.parametrize("name", ["", "   ", "x" * 201])
def test_project_name_required_and_bounded(name):
    with pytest.raises(ValidationError):
        ProjectCreate(name=name)


def test_project_commands_do_not_accept_tenant_or_author():
    with pytest.raises(ValidationError):
        ProjectCreate.model_validate({"name": "Проект", "tenant_id": str(uuid4())})


async def test_project_read_uses_verified_tenant(state):
    state.session.scalar.return_value = None
    with pytest.raises(HTTPException) as error:
        await projects.require_project(state.session, state.context.tenant_id, state.project.id)
    assert error.value.status_code == 404
    compiled = state.session.scalar.call_args.args[0].compile(dialect=postgresql.dialect())
    assert state.context.tenant_id in compiled.params.values()


async def test_stale_edit_cannot_overwrite_project(state, monkeypatch):
    monkeypatch.setattr(projects, "require_project", AsyncMock(return_value=state.project))
    with pytest.raises(HTTPException) as error:
        await projects.update_project(
            state.session, state.context, state.project.id, ProjectUpdate(name="Новое", version=2)
        )
    assert error.value.status_code == 409 and state.project.name == "Проект"
    state.session.commit.assert_not_awaited()


async def test_duplicate_project_name_including_archive_conflicts(state):
    state.session.scalar.return_value = uuid4()
    with pytest.raises(HTTPException) as error:
        await projects.create_project(state.session, state.context, ProjectCreate(name="проект"))
    assert error.value.status_code == 409
    state.session.add.assert_not_called()


async def test_rename_without_description_does_not_erase_it(state, monkeypatch):
    state.project.description = "Сохранённое описание"
    monkeypatch.setattr(projects, "require_project", AsyncMock(return_value=state.project))
    state.session.scalar.return_value = None
    await projects.update_project(
        state.session,
        state.context,
        state.project.id,
        ProjectUpdate(name="Новое название", version=1),
    )
    assert state.project.description == "Сохранённое описание" and state.project.version == 2


async def test_archived_project_cannot_be_reused_through_old_task_field(state):
    state.project.archived_at = datetime.now(UTC)
    state.session.scalar.return_value = state.project
    with pytest.raises(HTTPException) as error:
        await projects.get_or_create(state.session, state.context, "Проект")
    assert error.value.status_code == 409
    state.session.add.assert_not_called()


async def test_archive_preserves_tasks_and_emits_correct_product(state, monkeypatch):
    monkeypatch.setattr(projects, "require_project", AsyncMock(return_value=state.project))
    publish = AsyncMock()
    monkeypatch.setattr(entity_lifecycle, "publish_event", publish)
    await projects.archive_project(state.session, state.context, state.project.id, 1, archived=True)
    assert state.project.archived_at is not None and state.project.version == 2
    assert publish.call_args.kwargs["producer"] == "tasks"
    assert publish.call_args.kwargs["payload"]["entity_type"] == "project"
    assert all(not isinstance(call.args[0], Task) for call in state.session.add.call_args_list)
    state.session.commit.assert_awaited_once()


async def test_project_filter_precedes_pagination(state):
    state.session.scalar.return_value = 0
    state.session.execute.return_value = SimpleNamespace(all=lambda: [])
    await projects.list_projects(
        state.session,
        state.context.tenant_id,
        ListQuery(limit=10, offset=10),
        None,
        False,
        state.context.user_id,
        "mentions",
    )
    query = state.session.execute.call_args.args[0].compile(dialect=postgresql.dialect())
    assert " @> " in str(query) and "projects.archived_at IS NULL" in str(query)
    assert "project_read_states.user_id" in str(query)


async def test_all_discussions_have_one_server_page_and_tenant_scope(state):
    state.session.scalar.return_value = 0
    state.session.execute.return_value = SimpleNamespace(all=lambda: [])
    result, total = await discussion_index.list_discussions(
        state.session, state.context, ListQuery(limit=10, offset=10), "Поиск", "unread"
    )
    assert result == [] and total == 0
    compiled = state.session.execute.call_args.args[0].compile(dialect=postgresql.dialect())
    assert "UNION ALL" in str(compiled) and "project_timeline_entries" in str(compiled)
    assert "task_timeline_entries" in str(compiled) and "LIMIT" in str(compiled)
    assert list(compiled.params.values()).count(state.context.tenant_id) >= 2


async def test_link_moves_task_and_records_both_project_histories(state):
    task = Task(id=uuid4(), tenant_id=state.context.tenant_id, title="Задача", project_id=uuid4())
    old = Project(
        id=task.project_id, tenant_id=state.context.tenant_id, name="Прежний", archived_at=None
    )
    state.session.scalars.return_value = [old, state.project]
    await service._assign_project(state.session, state.context, task, state.project)
    codes = [call.args[0].event_code for call in state.session.add.call_args_list]
    assert codes == ["project.task_removed", "project.task_added", "task.project_set"]
    assert task.project_id == state.project.id
    state.session.commit.assert_not_awaited()


async def test_task_cannot_be_linked_to_archived_project(state):
    task = Task(id=uuid4(), tenant_id=state.context.tenant_id, title="Задача", project_id=None)
    state.project.archived_at = datetime.now(UTC)
    state.session.scalars.return_value = [state.project]
    with pytest.raises(HTTPException):
        await service._assign_project(state.session, state.context, task, state.project)
    assert task.project_id is None
    state.session.add.assert_not_called()


async def test_project_chat_retry_cannot_change_recipients(state, monkeypatch):
    monkeypatch.setattr(projects, "require_project", AsyncMock(return_value=state.project))
    state.session.scalar.return_value = SimpleNamespace(
        body="Текст", mentions=[{"user_id": str(uuid4())}]
    )
    with pytest.raises(HTTPException) as error:
        await project_timeline.send_message(
            state.session,
            state.context,
            state.project.id,
            TaskMessageCreate(body="Текст", client_message_id=uuid4()),
        )
    assert error.value.status_code == 409
    state.session.commit.assert_not_awaited()


async def test_project_chat_page_has_project_id_and_own_cursor(state, monkeypatch):
    monkeypatch.setattr(projects, "require_project", AsyncMock(return_value=state.project))
    row = SimpleNamespace(
        id=uuid4(),
        project_id=state.project.id,
        position=10,
        kind="message",
        author_id=state.context.user_id,
        author_name="Автор",
        body="Привет",
        client_message_id=uuid4(),
        event_code=None,
        event_data={},
        mentions=[],
        created_at=datetime.now(UTC),
    )
    state.session.scalars.return_value = [row]
    data = await project_timeline.list_entries(
        state.session, state.context, state.project.id, after=5
    )
    assert (
        data.items[0].project_id == state.project.id and "task_id" not in data.items[0].model_dump()
    )
    with pytest.raises(ValidationError):
        TaskTimelineEntryResponse.model_validate(row)
    query = state.session.scalars.call_args.args[0].compile(dialect=postgresql.dialect())
    assert "project_timeline_entries.position >" in str(query)


def test_migration_adds_project_workspace_without_rewriting_history():
    source = Path(__file__).parents[1] / "migrations_tenant/versions/0008_project_workspace.py"
    spec = importlib.util.spec_from_file_location("project_migration", source)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    output = StringIO()
    context = MigrationContext.configure(
        url="postgresql://", opts={"as_sql": True, "output_buffer": output}
    )
    with Operations.context(context):
        module.upgrade()
    sql = output.getvalue()
    assert (
        "CREATE TABLE project_timeline_entries" in sql and "CREATE TABLE project_read_states" in sql
    )
    assert "DELETE FROM" not in sql and "UPDATE " not in sql and "DROP " not in sql
    assert module.down_revision == "tasks_0003"
