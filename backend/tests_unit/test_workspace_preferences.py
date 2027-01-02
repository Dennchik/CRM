"""Контракт и изоляция личного рабочего стола без подключения к базам."""

import importlib.util
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy.dialects import postgresql

from app.core.tenant import TenantContext
from app.platform_core.ui_preferences import workspace as service


@pytest.mark.parametrize(
    "change",
    [
        {"task_scope": "other"},
        {"task_filter": "closed"},
        {"task_scope": True},
        {"task_filter": 1},
        {"blocks": []},
        {"unknown": True},
        {"header_hidden": ["not-a-tool"]},
        {"header_hidden": ["chats", "chats"]},
    ],
)
def test_rejects_invalid_layout(change):
    with pytest.raises(ValidationError):
        service.WorkspaceLayout.model_validate(change)


@pytest.mark.parametrize("version", [-1, True, "1"])
def test_strict_version(version):
    with pytest.raises(ValidationError):
        service.WorkspaceUpdate(expected_version=version, layout=service.WorkspaceLayout())


def test_defaults_are_independent():
    first = service.WorkspaceLayout()
    first.task_scope = "all"
    first.task_filter = "done"
    assert service.WorkspaceLayout.model_validate(first.model_dump()) == first
    assert service.WorkspaceLayout().task_scope == "mine"


@pytest.mark.parametrize("defaults", [{"unknown": str(uuid4())}, {"tasks": "invalid"}])
def test_default_list_references_are_typed(defaults):
    with pytest.raises(ValidationError):
        service.WorkspaceLayout(list_defaults=defaults)


@pytest.mark.parametrize("provided", [{}, {"tasks": str(uuid4())}])
async def test_workspace_save_preserves_default_list_choice(state, provided):
    session, context, _ = state
    identifier = uuid4()
    session.get.return_value = SimpleNamespace(layout={"list_defaults": {"tasks": str(identifier)}})
    session.scalar.return_value = 3
    result = await service.save_workspace(
        session,
        context,
        service.WorkspaceUpdate(
            expected_version=2,
            layout=service.WorkspaceLayout(tool="projects", list_defaults=provided),
        ),
    )
    assert result.layout.tool == "projects"
    assert result.layout.list_defaults == {"tasks": identifier}
    sql = session.scalar.call_args.args[0].compile(dialect=postgresql.dialect())
    assert sql.params["layout"]["list_defaults"] == {"tasks": str(identifier)}


@pytest.fixture
def state(monkeypatch):
    session = SimpleNamespace(
        scalar=AsyncMock(),
        get=AsyncMock(return_value=None),
        rollback=AsyncMock(),
        commit=AsyncMock(),
    )
    context = TenantContext(tenant_id=uuid4(), user_id=uuid4(), role_code="member")
    audit = AsyncMock()
    monkeypatch.setattr(service.identity_audit_recorder, "record", audit)
    return session, context, audit


async def test_read_default_filters_both_user_and_organization(state):
    session, context, _ = state
    session.scalar.return_value = None
    result = await service.read_workspace(session, context)
    assert result.version == 0
    statement = session.scalar.call_args.args[0].compile(dialect=postgresql.dialect())
    assert set(statement.params.values()) == {context.tenant_id, context.user_id}
    assert "tenant_id =" in str(statement) and "user_id =" in str(statement)
    session.commit.assert_not_awaited()


async def test_legacy_panel_format_returns_new_defaults_without_writing(state):
    session, context, _ = state
    session.scalar.return_value = SimpleNamespace(
        version=2,
        layout={"blocks": [], "shortcuts": []},
        updated_at=None,
    )
    result = await service.read_workspace(session, context)
    assert result.version == 2
    assert result.layout.task_scope == "mine"
    session.commit.assert_not_awaited()


async def test_create_scoped_and_audited_without_layout_contents(state):
    session, context, audit = state
    session.scalar.return_value = 1
    data = service.WorkspaceUpdate(expected_version=0, layout=service.WorkspaceLayout())
    result = await service.save_workspace(session, context, data)
    statement = session.scalar.call_args.args[0].compile(dialect=postgresql.dialect())
    assert statement.params["tenant_id"] == context.tenant_id
    assert statement.params["user_id"] == context.user_id
    assert "ON CONFLICT (tenant_id, user_id) DO NOTHING" in str(statement)
    assert result.version == 1
    assert audit.call_args.kwargs["details"] == {"version": 1}
    session.commit.assert_awaited_once()


async def test_update_compares_scope_and_version(state):
    session, context, _ = state
    session.scalar.return_value = 5
    await service.save_workspace(
        session,
        context,
        service.WorkspaceUpdate(expected_version=4, layout=service.WorkspaceLayout()),
    )
    statement = session.scalar.call_args.args[0].compile(dialect=postgresql.dialect())
    assert {context.tenant_id, context.user_id, 4} <= set(
        value for value in statement.params.values() if not isinstance(value, dict)
    )
    assert "version =" in str(statement)


@pytest.mark.parametrize("version", [0, 3])
async def test_conflict_never_commits_or_audits(state, version):
    session, context, audit = state
    session.scalar.return_value = None
    with pytest.raises(HTTPException) as error:
        await service.save_workspace(
            session,
            context,
            service.WorkspaceUpdate(expected_version=version, layout=service.WorkspaceLayout()),
        )
    assert error.value.status_code == 409
    session.rollback.assert_awaited_once()
    session.commit.assert_not_awaited()
    audit.assert_not_awaited()


def test_client_cannot_choose_user_or_organization():
    with pytest.raises(ValidationError):
        service.WorkspaceUpdate.model_validate(
            {
                "expected_version": 0,
                "layout": {},
                "user_id": str(uuid4()),
                "tenant_id": str(uuid4()),
            }
        )


def test_migration_offline_only_creates_personal_table():
    path = Path(__file__).parents[1] / "migrations_core/versions/0007_workspace_preferences.py"
    spec = importlib.util.spec_from_file_location("workspace_migration", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    buffer = StringIO()
    context = MigrationContext.configure(
        url="postgresql://",
        opts={
            "as_sql": True,
            "output_buffer": buffer,
        },
    )
    with Operations.context(context):
        module.upgrade()
    sql = buffer.getvalue()
    assert sql.count("CREATE TABLE") == 1
    assert "PRIMARY KEY (tenant_id, user_id)" in sql
    assert "REFERENCES memberships (tenant_id, user_id) ON DELETE CASCADE" in sql
    assert "DROP" not in sql and "DELETE FROM" not in sql
    assert module.down_revision == "core_0006"
    buffer.truncate(0)
    buffer.seek(0)
    with Operations.context(context):
        module.downgrade()
    assert buffer.getvalue().strip() == "DROP TABLE personal_workspace_preferences;"
