"""Личные настройки: проверенные ключи, изоляция участника и контроль версии."""

from datetime import datetime
from typing import Annotated, Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.dml import ReturningInsert, ReturningUpdate

from app.core.tenant import TenantContext
from app.platform_core.audit.service import identity_audit_recorder
from app.platform_core.ui_preferences.models import PersonalWorkspacePreference as Preference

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
    session: AsyncSession, context: TenantContext, data: WorkspaceUpdate
) -> WorkspaceResponse:
    layout = data.layout.model_dump()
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
    return WorkspaceResponse(version=version, layout=data.layout)
