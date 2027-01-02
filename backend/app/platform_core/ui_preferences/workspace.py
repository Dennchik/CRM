"""Личные настройки: проверенные ключи, изоляция участника и контроль версии."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.dml import ReturningInsert, ReturningUpdate

from app.core.tenant import TenantContext
from app.platform_core.audit.service import identity_audit_recorder
from app.platform_core.ui_preferences.models import PersonalWorkspacePreference as Preference
from app.platform_core.ui_preferences.views import RESOURCE_PERMISSIONS

HeaderNavigationKey = Literal[
    "chats", "calls", "calendar", "mail", "notifications", "documents", "disk", "boards", "feed"
]


def default_header_hidden() -> list[HeaderNavigationKey]:
    return ["boards", "feed"]


class WorkspaceLayout(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tool: Literal["all", "tasks", "projects", "chats", "channels"] = "all"
    task_scope: Literal["all", "mine"] = "mine"
    task_filter: Literal["all", "active", "done"] = "active"
    header_hidden: list[HeaderNavigationKey] = Field(
        default_factory=default_header_hidden, max_length=9
    )
    list_defaults: dict[str, UUID] = Field(default_factory=dict, max_length=15)

    @field_validator("list_defaults")
    @classmethod
    def known_list_defaults(cls, value: dict[str, UUID]) -> dict[str, UUID]:
        if set(value) - RESOURCE_PERMISSIONS.keys():
            raise ValueError("Неизвестный список представлений.")
        return value

    @field_validator("header_hidden")
    @classmethod
    def unique_header_items(cls, value: list[HeaderNavigationKey]) -> list[HeaderNavigationKey]:
        if len(set(value)) != len(value):
            raise ValueError("Пункт меню указан повторно.")
        return value


class WorkspaceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: Annotated[int, Field(strict=True, ge=0)]
    layout: WorkspaceLayout


class WorkspaceResponse(BaseModel):
    version: int
    layout: WorkspaceLayout
    updated_at: datetime | None = None


async def read_workspace(session: AsyncSession, context: TenantContext) -> WorkspaceResponse:
    item = await session.scalar(
        select(Preference).where(
            Preference.tenant_id == context.tenant_id, Preference.user_id == context.user_id
        )
    )
    return WorkspaceResponse(
        version=item.version if item else 0,
        # Старый пробный формат панелей заменяется только при следующем явном сохранении.
        layout=(
            WorkspaceLayout.model_validate(item.layout)
            if item and not {"blocks", "shortcuts"}.intersection(item.layout)
            else WorkspaceLayout()
        ),
        updated_at=item.updated_at if item else None,
    )


async def save_workspace(
    session: AsyncSession,
    context: TenantContext,
    data: WorkspaceUpdate,
    *,
    list_defaults: dict[str, UUID] | None = None,
) -> WorkspaceResponse:
    # Обычное сохранение рабочего стола не изменяет выбор списков, в том числе у старого клиента.
    if list_defaults is None:
        existing = await session.get(Preference, (context.tenant_id, context.user_id))
        stored = existing.layout.get("list_defaults", {}) if existing else {}
    else:
        stored = list_defaults
    saved_layout = WorkspaceLayout.model_validate(
        data.layout.model_dump() | {"list_defaults": stored}
    )
    layout = saved_layout.model_dump(mode="json")
    statement: ReturningInsert[int] | ReturningUpdate[int]
    if data.expected_version == 0:
        statement = (
            insert(Preference)
            .values(tenant_id=context.tenant_id, user_id=context.user_id, layout=layout, version=1)
            .on_conflict_do_nothing(index_elements=[Preference.tenant_id, Preference.user_id])
            .returning(Preference.version)
        )
    else:
        statement = (
            update(Preference)
            .where(
                Preference.tenant_id == context.tenant_id,
                Preference.user_id == context.user_id,
                Preference.version == data.expected_version,
            )
            .values(layout=layout, version=Preference.version + 1, updated_at=func.now())
            .returning(Preference.version)
        )
    version = await session.scalar(statement)
    if version is None:
        await session.rollback()
        raise HTTPException(
            409,
            detail={
                "code": "workspace_preference_conflict",
                "message": (
                    "Рабочий стол изменён в другой вкладке или на другом устройстве. "
                    "Загрузите настройки заново."
                ),
            },
        )
    await identity_audit_recorder.record(
        session,
        "ui.workspace.updated",
        actor_id=context.user_id,
        tenant_id=context.tenant_id,
        details={"version": version},
    )
    await session.commit()
    return WorkspaceResponse(version=version, layout=saved_layout)
