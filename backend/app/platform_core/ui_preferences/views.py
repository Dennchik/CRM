"""Личные и общие снимки условий и столбцов списков."""

from datetime import datetime
from typing import TYPE_CHECKING, Annotated, Literal, NoReturn
from unicodedata import normalize
from uuid import UUID, uuid4

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import delete, func, or_, select, text, true, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.dml import ReturningDelete, ReturningUpdate
from sqlalchemy.sql.elements import ColumnElement

from app.core.tenant import TenantContext
from app.platform_core.audit.service import identity_audit_recorder
from app.platform_core.authorization.permissions import has_permission
from app.platform_core.ui_preferences.models import SavedListView as View
from app.platform_core.ui_preferences.service import ColumnPreference

if TYPE_CHECKING:
    from app.platform_core.ui_preferences.workspace import WorkspaceResponse

RESOURCE_PERMISSIONS = {
    "tasks": "task.view",
    "companies": "company.view",
    "contacts": "contact.view",
    "leads": "lead.view",
    "deals": "deal.view",
    "activities": "activity.view",
    **{
        f"warehouse-{key}": "warehouse.view"
        for key in (
            "warehouses",
            "products",
            "balances",
            "movements",
            "documents-all",
            "documents-receipt",
            "documents-issue",
            "documents-transfer",
            "documents-adjustment",
        )
    },
}
QUERY_KEYS = {
    "tasks": {"search", "status", "priority", "due", "roles", "sort", "dir", "size", "archived"},
    "companies": {"search", "archived"},
    "contacts": {"search", "archived"},
    "leads": {"search", "status", "archived"},
    "deals": {"search", "status", "pipeline", "archived"},
    "activities": {"kind", "deal"},
    **{
        f"warehouse-{key}": {"sort", "dir", "size", "search", "archived"}
        for key in ("warehouses", "products")
    },
    "warehouse-balances": {"search", "sort", "dir", "size"},
    "warehouse-movements": {"sort", "dir", "size"},
    "warehouse-documents-all": {"search", "kind", "status", "sort", "dir", "size"},
    **{
        f"warehouse-documents-{key}": {"search", "status", "sort", "dir", "size"}
        for key in ("receipt", "issue", "transfer", "adjustment")
    },
}
TASK_SORTS = {
    "title",
    "updated_at",
    "due_date",
    "creator_name",
    "owner_name",
    "project_name",
    "tag_name",
}


def fail(status: int, code: str, message: str) -> NoReturn:
    raise HTTPException(status, detail={"code": code, "message": message})


def check_resource(context: TenantContext, resource: str) -> None:
    if resource not in RESOURCE_PERMISSIONS:
        fail(422, "unknown_view_resource", "Этот список не поддерживает сохранённые представления.")
    if not has_permission(context.role_code, RESOURCE_PERMISSIONS[resource]):
        fail(403, "permission_denied", "Нет права просмотра этого списка.")


def can_share(context: TenantContext) -> bool:
    return has_permission(context.role_code, "organization.manage")


class Configuration(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: dict[str, Annotated[str, Field(strict=True, max_length=200)]] = Field(max_length=12)
    columns: list[ColumnPreference] = Field(default_factory=list, max_length=150)

    @model_validator(mode="after")
    def unique_columns(self) -> "Configuration":
        if len({c.key for c in self.columns}) != len(self.columns):
            raise ValueError("Столбец указан повторно.")
        if self.columns and not any(c.visible for c in self.columns):
            raise ValueError("Выберите хотя бы один столбец.")
        return self


class ViewInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=80)
    configuration: Configuration

    @field_validator("name", mode="before")
    @classmethod
    def normalized_name(cls, value: object) -> object:
        return normalize("NFKC", value).strip() if isinstance(value, str) else value


class ViewCreate(ViewInput):
    scope: Literal["personal", "shared"] = "personal"


class ViewUpdate(ViewInput):
    expected_version: Annotated[int, Field(strict=True, ge=1)]


class DefaultViewUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: Annotated[int, Field(strict=True, ge=0)]
    view_id: UUID | None


class ViewResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    name: str
    scope: Literal["personal", "shared"]
    configuration: Configuration
    version: int
    updated_at: datetime


class ViewList(BaseModel):
    items: list[ViewResponse]
    can_share: bool


def validate_configuration(resource: str, data: Configuration) -> None:
    query = data.query
    if set(query) - QUERY_KEYS[resource]:
        fail(422, "invalid_view_query", "Сохранение этих условий списка не поддерживается.")
    if resource == "activities":
        if data.columns:
            fail(422, "invalid_view_columns", "Лента активностей сохраняет только фильтры.")
    elif not data.columns:
        fail(422, "invalid_view_columns", "Выберите столбцы таблицы.")
    choices = {"archived": {"true"}}
    if resource == "tasks":
        choices |= {
            "priority": {"low", "normal", "high"},
            "due": {"overdue", "soon"},
            "sort": TASK_SORTS,
            "dir": {"asc", "desc"},
            "size": {"5", "10", "20", "50", "100"},
        }
        for key, allowed in {
            "roles": {"doer", "helper", "assigner", "observer"},
            "status": {"open", "in_progress", "review", "deferred", "done", "canceled"},
        }.items():
            if key in query and not set(query[key].split(",")) <= allowed:
                fail(422, "invalid_view_query", "Недопустимые условия задач.")
    elif resource == "leads":
        choices["status"] = {"new", "in_progress", "qualified", "converted", "rejected"}
    elif resource == "deals":
        choices["status"] = {"open", "won", "lost"}
        if "pipeline" in query:
            try:
                UUID(query["pipeline"])
            except ValueError:
                fail(422, "invalid_view_query", "Неверный идентификатор воронки.")
    elif resource == "activities":
        choices["kind"] = {"call", "email", "meeting", "note", "other"}
        if "deal" in query:
            try:
                UUID(query["deal"])
            except ValueError:
                fail(422, "invalid_view_query", "Неверный идентификатор сделки.")
    elif resource.startswith("warehouse-"):
        choices |= {"dir": {"asc", "desc"}, "size": {"5", "10", "20", "50", "100"}}
        if resource in {"warehouse-warehouses", "warehouse-products"}:
            choices["sort"] = {"name", "code", "detail", "state"}
        elif resource == "warehouse-balances":
            choices["sort"] = {
                "default",
                "product",
                "warehouse_name",
                "unit",
                "on_hand",
                "reserved",
                "available",
            }
        elif resource == "warehouse-movements":
            choices["sort"] = {"default", "date", "quantity", "unit"}
        else:
            choices |= {
                "sort": {"default", "name", "status", "date", "warehouse", "lines", "comment"},
                "kind": {"receipt", "issue", "transfer", "adjustment", "reversal"},
                "status": {"draft", "posted", "cancelled", "reversed"},
            }
    if any(key in query and query[key] not in allowed for key, allowed in choices.items()):
        fail(422, "invalid_view_query", "Недопустимое значение условия списка.")


def visible(context: TenantContext, resource: str) -> tuple[ColumnElement[bool], ...]:
    return (
        View.tenant_id == context.tenant_id,
        View.resource == resource,
        or_(View.scope == "shared", View.owner_id == context.user_id),
    )


async def set_default_view(
    session: AsyncSession, context: TenantContext, resource: str, data: DefaultViewUpdate
) -> "WorkspaceResponse":
    from app.platform_core.ui_preferences import workspace

    check_resource(context, resource)
    if data.view_id is not None:
        item = await session.scalar(
            select(View)
            .where(*visible(context, resource), View.id == data.view_id)
            .with_for_update(read=True, key_share=True)
        )
        if item is None:
            fail(404, "view_not_found", "Представление не найдено или недоступно.")
    current = await workspace.read_workspace(session, context)
    if current.version != data.expected_version:
        fail(
            409,
            "workspace_preference_conflict",
            "Настройки изменились. Обновите их перед выбором представления.",
        )
    defaults = dict(current.layout.list_defaults)
    if data.view_id is None:
        defaults.pop(resource, None)
    else:
        defaults[resource] = data.view_id
    return await workspace.save_workspace(
        session,
        context,
        workspace.WorkspaceUpdate(expected_version=data.expected_version, layout=current.layout),
        list_defaults=defaults,
    )


async def list_views(session: AsyncSession, context: TenantContext, resource: str) -> ViewList:
    check_resource(context, resource)
    rows = await session.scalars(
        select(View)
        .where(*visible(context, resource))
        .order_by(View.scope, View.name_key)
        .limit(100)
    )
    return ViewList(
        items=[ViewResponse.model_validate(row) for row in rows], can_share=can_share(context)
    )


async def record(session: AsyncSession, context: TenantContext, item: View, action: str) -> None:
    await identity_audit_recorder.record(
        session,
        f"ui.list_view.{action}",
        actor_id=context.user_id,
        tenant_id=context.tenant_id,
        details={
            "view_id": str(item.id),
            "resource": item.resource,
            "scope": item.scope,
            "version": item.version,
        },
    )


async def create_view(
    session: AsyncSession, context: TenantContext, resource: str, data: ViewCreate
) -> ViewResponse:
    check_resource(context, resource)
    validate_configuration(resource, data.configuration)
    if data.scope == "shared" and not can_share(context):
        fail(403, "permission_denied", "Общие представления изменяет администратор организации.")
    # Одна блокировка на квоту; разные организации друг друга не блокируют.
    owner = str(context.user_id) if data.scope == "personal" else "all"
    bucket = f"list-views:{context.tenant_id}:{resource}:{data.scope}:{owner}"
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:bucket, 0))"), {"bucket": bucket}
    )
    quota = [
        View.tenant_id == context.tenant_id,
        View.resource == resource,
        View.scope == data.scope,
    ]
    if data.scope == "personal":
        quota.append(View.owner_id == context.user_id)
    if (await session.scalar(select(func.count()).select_from(View).where(*quota)) or 0) >= 50:
        fail(409, "view_limit", "Достигнут предел: 50 представлений этого вида для списка.")
    item = View(
        id=uuid4(),
        tenant_id=context.tenant_id,
        owner_id=context.user_id,
        resource=resource,
        scope=data.scope,
        name=data.name,
        name_key=normalize("NFKC", data.name).casefold(),
        configuration=data.configuration.model_dump(),
        version=1,
    )
    session.add(item)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        fail(409, "view_name_conflict", "Представление с таким названием уже существует.")
    await record(session, context, item, "created")
    result = ViewResponse.model_validate(item)
    await session.commit()
    return result


async def mutate_view(
    session: AsyncSession,
    context: TenantContext,
    resource: str,
    view_id: UUID,
    version: int,
    data: ViewUpdate | None,
) -> ViewResponse | None:
    check_resource(context, resource)
    if data:
        validate_configuration(resource, data.configuration)
    # Условие доступа включено в запись, а не только в предварительное чтение.
    access = true() if can_share(context) else View.scope == "personal"
    statement = update(View).where(
        *visible(context, resource), View.id == view_id, access, View.version == version
    )
    command: ReturningUpdate[View] | ReturningDelete[View]
    if data:
        statement = statement.values(
            name=data.name,
            name_key=normalize("NFKC", data.name).casefold(),
            configuration=data.configuration.model_dump(),
            version=View.version + 1,
            updated_at=func.now(),
        )
        command = statement.returning(View)
    else:
        command = (
            delete(View)
            .where(*visible(context, resource), View.id == view_id, access, View.version == version)
            .returning(View)
        )
    try:
        item = await session.scalar(command)
    except IntegrityError:
        await session.rollback()
        fail(409, "view_name_conflict", "Представление с таким названием уже существует.")
    if item is None:
        await session.rollback()
        # Не раскрываем наличие чужого личного представления.
        existing = await session.scalar(
            select(View).where(*visible(context, resource), View.id == view_id)
        )
        if existing is None:
            fail(404, "view_not_found", "Представление не найдено.")
        if existing.scope == "shared" and not can_share(context):
            fail(
                403, "permission_denied", "Общие представления изменяет администратор организации."
            )
        fail(
            409,
            "view_version_conflict",
            "Представление уже изменено. Обновите список перед сохранением.",
        )
    await record(session, context, item, "updated" if data else "deleted")
    result = ViewResponse.model_validate(item) if data else None
    await session.commit()
    return result
