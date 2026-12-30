"""Проверенные контракты и конкурентное сохранение общего представления."""

from datetime import datetime
from typing import Annotated

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.dml import ReturningInsert, ReturningUpdate

from app.core.tenant import TenantContext
from app.platform_core.audit.service import identity_audit_recorder
from app.platform_core.ui_preferences.models import OrganizationTablePreference as Preference

ALLOWED_TABLES = frozenset(
    {"tasks:my-tasks"}
    | {
        f"warehouse:{key}"
        for key in (
            "warehouse",
            "product",
            "balances",
            "movements",
            "document-lines",
            "document-history",
            "documents",
            "documents-all",
            "documents-receipt",
            "documents-issue",
            "documents-transfer",
            "documents-adjustment",
        )
    }
)


class ColumnPreference(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str = Field(pattern=r"^[A-Za-z0-9_]{1,80}$")
    visible: Annotated[bool, Field(strict=True)]
    order: Annotated[int, Field(strict=True, ge=0, le=200)]
    label: str | None = Field(default=None, max_length=80)


class PreferenceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: Annotated[int, Field(strict=True, ge=0)]
    columns: list[ColumnPreference] = Field(min_length=1, max_length=150)

    @model_validator(mode="after")
    def unique_keys(self) -> "PreferenceUpdate":
        if len({column.key for column in self.columns}) != len(self.columns):
            raise ValueError("Поле указано несколько раз.")
        return self


class PreferenceResponse(BaseModel):
    version: int
    columns: list[ColumnPreference] | None
    updated_at: datetime | None = None
    can_manage: bool


def validate_table_key(key: str) -> None:
    if key not in ALLOWED_TABLES:
        raise HTTPException(422, detail="Неизвестный список настроек таблицы.")


async def read_preferences(
    session: AsyncSession, context: TenantContext, key: str
) -> PreferenceResponse:
    validate_table_key(key)
    item = await session.scalar(
        select(Preference).where(
            Preference.tenant_id == context.tenant_id, Preference.table_key == key
        )
    )
    from app.platform_core.authorization.permissions import has_permission

    return PreferenceResponse(
        version=item.version if item else 0,
        columns=item.columns if item else None,
        updated_at=item.updated_at if item else None,
        can_manage=has_permission(context.role_code, "organization.manage"),
    )


async def save_preferences(
    session: AsyncSession, context: TenantContext, key: str, data: PreferenceUpdate
) -> PreferenceResponse:
    validate_table_key(key)
    columns = [column.model_dump(exclude_none=True) for column in data.columns]
    statement: ReturningInsert[int] | ReturningUpdate[int]
    if data.expected_version == 0:
        statement = (
            insert(Preference)
            .values(
                tenant_id=context.tenant_id,
                table_key=key,
                columns=columns,
                version=1,
                updated_by=context.user_id,
            )
            .on_conflict_do_nothing(index_elements=[Preference.tenant_id, Preference.table_key])
            .returning(Preference.version)
        )
    else:
        statement = (
            update(Preference)
            .where(
                Preference.tenant_id == context.tenant_id,
                Preference.table_key == key,
                Preference.version == data.expected_version,
            )
            .values(
                columns=columns,
                version=Preference.version + 1,
                updated_by=context.user_id,
                updated_at=func.now(),
            )
            .returning(Preference.version)
        )
    version = await session.scalar(statement)
    if version is None:
        await session.rollback()
        raise HTTPException(
            409,
            detail={
                "code": "table_preference_conflict",
                "message": "Общие настройки уже изменены. Откройте окно настроек заново.",
            },
        )
    await identity_audit_recorder.record(
        session,
        "ui.table_preferences.shared_updated",
        actor_id=context.user_id,
        tenant_id=context.tenant_id,
        details={"table_key": key, "version": version},
    )
    await session.commit()
    return PreferenceResponse(version=version, columns=data.columns, can_manage=True)
