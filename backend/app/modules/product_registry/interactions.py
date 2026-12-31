"""Явное разрешение взаимодействия продуктов; пространство настроек принадлежит платформе."""

from datetime import UTC, datetime
from typing import cast
from uuid import UUID, uuid4

from fastapi import HTTPException
from pydantic import AwareDatetime, BaseModel, ConfigDict, StrictBool, model_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenant import TenantContext
from app.modules.audit import service as audit
from app.modules.product_registry import service as products
from app.modules.product_registry.models import TenantProductConfiguration
from app.platform_core.authorization.permissions import has_permission
from app.platform_core.product_registry.contracts import PLATFORM_INTERACTIONS_KEY

INTERACTION_CODE = "tasks.completion_activity"
CONSUMER_CODE = "platform.tasks_completion_activity.v1"


class InteractionState(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: StrictBool = False
    version: UUID | None = None
    enabled_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def enabled_has_revision(self) -> "InteractionState":
        if self.enabled and (self.version is None or self.enabled_at is None):
            raise ValueError("Включённое взаимодействие должно иметь версию и время включения")
        return self


class InteractionUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: StrictBool
    expected_version: UUID | None = None


class InteractionInfo(InteractionState):
    code: str = INTERACTION_CODE
    title: str = "Завершение задачи — активность клиента"
    description: str = (
        "Добавлять одну запись активности при завершении задачи, "
        "связанной со сделкой, компанией, контактом или лидом."
    )
    available: bool


async def get_state(session: AsyncSession, tenant_id: UUID) -> InteractionState:
    row = await session.get(TenantProductConfiguration, (tenant_id, "tasks"))
    if row is None:
        return InteractionState()
    settings = platform_namespace(row.configuration)
    return InteractionState.model_validate(settings.get(INTERACTION_CODE, {}))


async def get_info(session: AsyncSession, tenant_id: UUID) -> InteractionInfo:
    available = True
    for product in ("crm", "tasks"):
        try:
            await products.ensure_product_active(session, tenant_id, product)
        except HTTPException as error:
            if error.status_code not in {403, 409}:
                raise
            available = False
    state = await get_state(session, tenant_id)
    return InteractionInfo(**state.model_dump(), available=available)


async def configure(
    session: AsyncSession,
    context: TenantContext,
    data: InteractionUpdate,
) -> InteractionInfo:
    if not has_permission(context.role_code, "product.manage"):
        raise HTTPException(
            403,
            detail={"code": "permission_denied", "message": "Нужны права управления продуктами."},
        )
    # Тот же порядок блокировок, что при настройке и смене состояния продукта.
    await products._lock_tenant_installations(session, context.tenant_id)
    state = await get_state(session, context.tenant_id)
    if state.version != data.expected_version:
        raise HTTPException(
            409,
            detail={
                "code": "interaction_version_conflict",
                "message": "Настройка уже изменена. Обновите её перед повтором.",
            },
        )
    if data.enabled:
        for product in ("crm", "tasks"):
            await products.ensure_product_active(session, context.tenant_id, product)
    if state.enabled == data.enabled:
        return await get_info(session, context.tenant_id)
    updated = InteractionState(
        enabled=data.enabled,
        version=uuid4(),
        enabled_at=datetime.now(UTC) if data.enabled else state.enabled_at,
    )
    row = await session.get(TenantProductConfiguration, (context.tenant_id, "tasks"))
    if row is None:
        row = TenantProductConfiguration(
            tenant_id=context.tenant_id, product_code="tasks", configuration={}
        )
        session.add(row)
    configuration = dict(row.configuration)
    settings = platform_namespace(configuration)
    settings[INTERACTION_CODE] = updated.model_dump(mode="json")
    configuration[PLATFORM_INTERACTIONS_KEY] = settings
    row.configuration = configuration
    row.updated_by = context.user_id
    await audit.record(
        session,
        "interaction.configured",
        tenant_id=context.tenant_id,
        actor_id=context.user_id,
        details={
            "code": INTERACTION_CODE,
            "enabled": data.enabled,
            "version": str(updated.version),
        },
    )
    await session.commit()
    return await get_info(session, context.tenant_id)


def platform_namespace(configuration: dict[str, object]) -> dict[str, object]:
    value = configuration.get(PLATFORM_INTERACTIONS_KEY, {})
    if not isinstance(value, dict) or not all(isinstance(key, str) for key in value):
        raise ValueError("Повреждено пространство настроек взаимодействий платформы")
    return cast(dict[str, object], dict(value))
