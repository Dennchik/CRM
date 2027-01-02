"""Изоляция представлений и миграция без подключения к базам."""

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
from sqlalchemy.exc import IntegrityError

from app.core.tenant import TenantContext
from app.platform_core.ui_preferences import views as service


def config(query=None):
    return service.Configuration(
        query=query or {}, columns=[dict(key="title", visible=True, order=0)]
    )


def row(context, scope="personal", version=1):
    return service.View(
        id=uuid4(),
        tenant_id=context.tenant_id,
        owner_id=context.user_id,
        resource="tasks",
        scope=scope,
        name="Мои задачи",
        name_key="мои задачи",
        configuration=config().model_dump(),
        version=version,
        updated_at=datetime.now(UTC),
    )


@pytest.fixture
def state(monkeypatch):
    session = SimpleNamespace(
        scalar=AsyncMock(),
        scalars=AsyncMock(),
        execute=AsyncMock(),
        flush=AsyncMock(),
        rollback=AsyncMock(),
        commit=AsyncMock(),
        add=Mock(),
    )
    context = TenantContext(tenant_id=uuid4(), user_id=uuid4(), role_code="member")
    audit = AsyncMock()
    monkeypatch.setattr(service.identity_audit_recorder, "record", audit)
    return session, context, audit


@pytest.mark.parametrize(
    "query",
    [
        {"tenant_id": str(uuid4())},
        {"page": "2"},
        {"sort": "password"},
        {"size": "100000"},
        {"status": "open,foreign"},
        {"roles": "admin"},
        {"archived": "yes"},
        {"dir": "sql"},
    ],
)
def test_invalid_task_query(query):
    with pytest.raises(HTTPException) as error:
        service.validate_configuration("tasks", config(query))
    assert error.value.status_code == 422


@pytest.mark.parametrize(
    "change",
    [{"owner_id": str(uuid4())}, {"tenant_id": str(uuid4())}, {"name": "  "}, {"scope": "public"}],
)
def test_untrusted_create_fields(change):
    with pytest.raises(ValidationError):
        service.ViewCreate.model_validate(
            dict(name="Название", configuration=config().model_dump()) | change
        )


@pytest.mark.parametrize("version", [True, "1", 0, -1])
def test_strict_version(version):
    with pytest.raises(ValidationError):
        service.ViewUpdate(name="Название", configuration=config(), expected_version=version)


def test_name_normalizes_before_size_validation():
    assert service.ViewCreate(name=" ＴＥＳＴ ", configuration=config()).name == "TEST"
    with pytest.raises(ValidationError):
        service.ViewCreate(name="ﷺ" * 80, configuration=config())


def test_resource_rejects_foreign_filters():
    service.validate_configuration("deals", config({"pipeline": str(uuid4()), "status": "won"}))
    with pytest.raises(HTTPException):
        service.validate_configuration("companies", config({"status": "won"}))


@pytest.mark.parametrize(
    "resource,query",
    [
        ("activities", {"kind": "call", "deal": str(uuid4())}),
        (
            "warehouse-warehouses",
            {"search": "Основной", "archived": "true", "sort": "code", "size": "10"},
        ),
        ("warehouse-products", {"search": "Товар", "sort": "detail", "dir": "desc"}),
        ("warehouse-balances", {"sort": "available", "size": "20"}),
        ("warehouse-movements", {"sort": "quantity", "dir": "desc"}),
        ("warehouse-documents-all", {"kind": "reversal", "status": "posted", "sort": "date"}),
        ("warehouse-documents-receipt", {"status": "draft", "sort": "name"}),
        ("warehouse-documents-issue", {"status": "cancelled"}),
        ("warehouse-documents-transfer", {"sort": "warehouse"}),
        ("warehouse-documents-adjustment", {"sort": "comment"}),
    ],
)
def test_extended_resource_contracts(resource, query):
    data = service.Configuration(
        query=query, columns=[] if resource == "activities" else config().columns
    )
    service.validate_configuration(resource, data)


@pytest.mark.parametrize(
    "resource,query",
    [
        ("activities", {"kind": "sql"}),
        ("activities", {"deal": "invalid"}),
        ("warehouse-documents-receipt", {"kind": "issue"}),
        ("warehouse-movements", {"warehouse_id": str(uuid4())}),
        ("warehouse-movements", {"product_id": str(uuid4())}),
        ("warehouse-movements", {"sort": "available"}),
        ("warehouse-balances", {"sort": "quantity"}),
        ("warehouse-products", {"size": "500"}),
        ("warehouse-documents-all", {"status": "done"}),
    ],
)
def test_extended_resources_reject_wrong_context(resource, query):
    with pytest.raises(HTTPException):
        service.validate_configuration(
            resource,
            service.Configuration(
                query=query, columns=[] if resource == "activities" else config().columns
            ),
        )


def test_feed_has_no_fake_columns_and_tables_require_columns():
    with pytest.raises(HTTPException):
        service.validate_configuration("activities", config())
    with pytest.raises(HTTPException):
        service.validate_configuration(
            "warehouse-products", service.Configuration(query={}, columns=[])
        )


async def test_list_filters_organization_personal_owner_and_shared(state):
    session, context, _ = state
    session.scalars.return_value = [row(context), row(context, "shared")]
    result = await service.list_views(session, context, "tasks")
    statement = session.scalars.call_args.args[0].compile(dialect=postgresql.dialect())
    assert {context.tenant_id, context.user_id, "tasks", "shared", 100} <= set(
        statement.params.values()
    )
    assert (
        "scope =" in str(statement) and " OR " in str(statement) and "tenant_id =" in str(statement)
    )
    assert len(result.items) == 2 and not result.can_share
    session.commit.assert_not_awaited()


async def test_member_cannot_create_shared_or_unknown_resource(state):
    session, context, audit = state
    for resource, scope, status in [("tasks", "shared", 403), ("other", "personal", 422)]:
        with pytest.raises(HTTPException) as error:
            await service.create_view(
                session,
                context,
                resource,
                service.ViewCreate(name="Тест", scope=scope, configuration=config()),
            )
        assert error.value.status_code == status
    session.execute.assert_not_awaited()
    session.add.assert_not_called()
    audit.assert_not_awaited()


async def test_create_lock_quota_owner_and_audit_redaction(state):
    session, context, audit = state
    session.scalar.return_value = 0

    async def fill_date():
        session.add.call_args.args[0].updated_at = datetime.now(UTC)

    session.flush.side_effect = fill_date
    result = await service.create_view(
        session,
        context,
        "tasks",
        service.ViewCreate(
            name="Секретное название", configuration=config({"search": "Личный поиск"})
        ),
    )
    assert result.version == 1
    item = session.add.call_args.args[0]
    assert item.tenant_id == context.tenant_id and item.owner_id == context.user_id
    assert str(context.tenant_id) in session.execute.call_args.args[1]["bucket"]
    assert str(context.user_id) in session.execute.call_args.args[1]["bucket"]
    assert "Секретное" not in str(audit.call_args) and "Личный поиск" not in str(audit.call_args)
    session.commit.assert_awaited_once()


async def test_quota_and_duplicate_names_do_not_commit(state):
    session, context, audit = state
    session.scalar.return_value = 50
    data = service.ViewCreate(name="Тест", configuration=config())
    with pytest.raises(HTTPException) as error:
        await service.create_view(session, context, "tasks", data)
    assert error.value.detail["code"] == "view_limit"
    session.add.assert_not_called()
    session.scalar.return_value = 0
    session.flush.side_effect = IntegrityError("insert", {}, Exception())
    with pytest.raises(HTTPException) as error:
        await service.create_view(session, context, "tasks", data)
    assert error.value.detail["code"] == "view_name_conflict"
    session.rollback.assert_awaited_once()
    session.commit.assert_not_awaited()
    audit.assert_not_awaited()


@pytest.mark.parametrize("deleting", [False, True])
async def test_mutation_scopes_write_and_compares_version(state, deleting):
    session, context, _ = state
    item = row(context, version=2)
    session.scalar.return_value = item
    data = (
        None
        if deleting
        else service.ViewUpdate(name="Изменено", configuration=config(), expected_version=1)
    )
    await service.mutate_view(session, context, "tasks", item.id, 1, data)
    sql = session.scalar.call_args.args[0].compile(dialect=postgresql.dialect())
    assert {context.tenant_id, context.user_id, item.id, "tasks", "personal", 1} <= set(
        value for value in sql.params.values() if not isinstance(value, dict)
    )
    session.commit.assert_awaited_once()


@pytest.mark.parametrize("existing,status", [(None, 404), ("personal", 409), ("shared", 403)])
async def test_conflict_forbidden_and_hidden_personal(state, existing, status):
    session, context, audit = state
    item = row(context, existing) if existing else None
    session.scalar.side_effect = [None, item]
    with pytest.raises(HTTPException) as error:
        await service.mutate_view(session, context, "tasks", uuid4(), 1, None)
    assert error.value.status_code == status
    session.commit.assert_not_awaited()
    audit.assert_not_awaited()


async def test_administrator_can_update_shared_with_version(state):
    session, context, _ = state
    context = TenantContext(tenant_id=context.tenant_id, user_id=context.user_id, role_code="admin")
    item = row(context, "shared", 3)
    session.scalar.return_value = item
    result = await service.mutate_view(
        session,
        context,
        "tasks",
        item.id,
        2,
        service.ViewUpdate(name="Общее", configuration=config(), expected_version=2),
    )
    assert result and result.scope == "shared"
    sql = str(session.scalar.call_args.args[0].compile(dialect=postgresql.dialect()))
    assert "version =" in sql and "tenant_id =" in sql


@pytest.mark.parametrize("scope", ["personal", "shared"])
async def test_member_selects_accessible_default_without_changing_shared_view(state, scope):
    from app.platform_core.ui_preferences.workspace import WorkspaceLayout

    session, context, audit = state
    item = row(context, scope)
    layout = WorkspaceLayout(tool="projects", header_hidden=["feed"])
    current = SimpleNamespace(version=2, layout=layout.model_dump(mode="json"), updated_at=None)
    session.scalar.side_effect = [item, current, 3]
    result = await service.set_default_view(
        session, context, "tasks", service.DefaultViewUpdate(expected_version=2, view_id=item.id)
    )
    assert result.version == 3 and result.layout.list_defaults == {"tasks": item.id}
    assert result.layout.tool == "projects" and result.layout.header_hidden == ["feed"]
    sql = session.scalar.call_args_list[0].args[0].compile(dialect=postgresql.dialect())
    assert "FOR KEY SHARE" in str(sql)
    assert {context.tenant_id, context.user_id, "tasks", item.id} <= set(sql.params.values())
    assert "Мои задачи" not in str(audit.call_args)
    session.add.assert_not_called()


async def test_default_cannot_reference_foreign_private_or_other_list(state):
    session, context, audit = state
    session.scalar.return_value = None
    with pytest.raises(HTTPException) as error:
        await service.set_default_view(
            session,
            context,
            "tasks",
            service.DefaultViewUpdate(expected_version=0, view_id=uuid4()),
        )
    assert error.value.status_code == 404
    session.commit.assert_not_awaited()
    audit.assert_not_awaited()


async def test_default_uses_workspace_version_and_preserves_other_list_choices(state):
    from app.platform_core.ui_preferences.workspace import WorkspaceLayout

    session, context, _ = state
    other = uuid4()
    current = SimpleNamespace(
        version=4,
        layout=WorkspaceLayout(list_defaults={"tasks": uuid4(), "companies": other}).model_dump(
            mode="json"
        ),
        updated_at=None,
    )
    session.scalar.side_effect = [current, 5]
    result = await service.set_default_view(
        session, context, "tasks", service.DefaultViewUpdate(expected_version=4, view_id=None)
    )
    assert result.layout.list_defaults == {"companies": other}
    session.scalar.side_effect = [current]
    with pytest.raises(HTTPException) as error:
        await service.set_default_view(
            session, context, "tasks", service.DefaultViewUpdate(expected_version=3, view_id=None)
        )
    assert error.value.status_code == 409


def test_migration_creates_only_view_table_and_guards_downgrade():
    path = Path(__file__).parents[1] / "migrations_core/versions/0008_saved_list_views.py"
    spec = importlib.util.spec_from_file_location("views_migration", path)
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
    assert module.down_revision == "core_0007"
    assert sql.count("CREATE TABLE") == 1 and "CREATE TABLE saved_list_views" in sql
    assert "WHERE scope = 'personal'" in sql and "WHERE scope = 'shared'" in sql
    assert "memberships (tenant_id, user_id)" in sql
    output.truncate(0)
    output.seek(0)
    with Operations.context(context):
        module.downgrade()
    assert "RAISE EXCEPTION" in output.getvalue()


async def test_transport_enforces_shared_rights_and_forbids_identity_input(state):
    import httpx
    from fastapi import FastAPI

    from app.api.v1.deps import get_core_db_session, get_core_verified_tenant_context
    from app.api.v1.endpoints.list_views import router

    session, context, _ = state
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_core_db_session] = lambda: session
    app.dependency_overrides[get_core_verified_tenant_context] = lambda: context
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post(
            "/platform/list-views/tasks",
            json={"name": "Общее", "scope": "shared", "configuration": config().model_dump()},
        )
        assert response.status_code == 403
        response = await client.post(
            "/platform/list-views/tasks",
            json={
                "name": "Личное",
                "owner_id": str(uuid4()),
                "configuration": config().model_dump(),
            },
        )
        assert response.status_code == 422
        response = await client.get("/platform/list-views/unknown")
        assert response.status_code == 422
    session.add.assert_not_called()
    session.commit.assert_not_awaited()
