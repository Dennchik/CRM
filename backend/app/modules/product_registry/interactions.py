"""Явное разрешение взаимодействия продуктов; пространство настроек принадлежит платформе."""

from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import cast
from uuid import UUID, uuid4

from fastapi import HTTPException
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StrictBool, model_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenant import TenantContext
from app.modules.audit import service as audit
from app.modules.product_registry import service as products
from app.modules.product_registry.models import TenantProductConfiguration
from app.platform_core.authorization.permissions import has_permission
from app.platform_core.automations.designer_contracts import DesignerState, ProcessDefinition
from app.platform_core.product_registry.contracts import PLATFORM_INTERACTIONS_KEY

INTERACTION_CODE = "tasks.completion_activity"
CONSUMER_CODE = "platform.tasks_completion_activity.v1"


@dataclass(frozen=True)
class InteractionProfile:
    code: str
    consumer: str
    product: str
    title: str
    description: str
    rule_id: UUID | None = None

    def definition(self) -> ProcessDefinition:
        if self.product == "warehouse":
            return ProcessDefinition(
                name=self.title,
                trigger="warehouse.document.changed",
                action="crm.record_warehouse_document_activity",
                targets=["company", "deal"],
            )
        return ProcessDefinition()


TASK_PROFILE = InteractionProfile(
    INTERACTION_CODE,
    CONSUMER_CODE,
    "tasks",
    "Завершение задачи — активность клиента",
    "Добавлять одну запись активности при завершении задачи, "
    "связанной со сделкой, компанией, контактом или лидом.",
)
WAREHOUSE_PROFILE = InteractionProfile(
    "warehouse.document_activity",
    "platform.warehouse_document_activity.v1",
    "warehouse",
    "Склад — активность клиента",
    "Добавлять активность в явно связанные компании и сделки "
    "при проведении или сторно складского документа.",
)


class InteractionState(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: StrictBool = False
    version: UUID | None = None
    enabled_at: AwareDatetime | None = None
    designer: DesignerState = Field(default_factory=DesignerState)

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


async def get_state(
    session: AsyncSession, tenant_id: UUID, profile: InteractionProfile = TASK_PROFILE
) -> InteractionState:
    row = await session.get(TenantProductConfiguration, (tenant_id, profile.product))
    if row is None and profile.rule_id is not None:
        raise HTTPException(404, detail="Правило не найдено.")
    if row is None:
        return InteractionState(designer=DesignerState(draft=profile.definition()))
    settings = platform_namespace(row.configuration)
    if profile.rule_id is not None and profile.code not in settings:
        raise HTTPException(404, detail="Правило не найдено.")
    state = InteractionState.model_validate(
        settings.get(
            profile.code, {"designer": {"draft": profile.definition().model_dump(mode="json")}}
        )
    )
    for definition in (state.designer.draft, state.designer.published):
        if definition is not None and definition.trigger != profile.definition().trigger:
            raise ValueError("Сценарий настройки не соответствует продукту.")
    return state


async def get_info(
    session: AsyncSession, tenant_id: UUID, profile: InteractionProfile = TASK_PROFILE
) -> InteractionInfo:
    available = True
    for product in ("crm", profile.product):
        try:
            await products.ensure_product_active(session, tenant_id, product)
        except HTTPException as error:
            if error.status_code not in {403, 409}:
                raise
            available = False
    state = await get_state(session, tenant_id, profile)
    return InteractionInfo(
        **state.model_dump(),
        code=profile.code,
        title=profile.title,
        description=profile.description,
        available=available,
    )


async def configure(
    session: AsyncSession,
    context: TenantContext,
    data: InteractionUpdate,
    profile: InteractionProfile = TASK_PROFILE,
) -> InteractionInfo:
    if not has_permission(context.role_code, "product.manage"):
        raise HTTPException(
            403,
            detail={"code": "permission_denied", "message": "Нужны права управления продуктами."},
        )
    # Тот же порядок блокировок, что при настройке и смене состояния продукта.
    await products._lock_tenant_installations(session, context.tenant_id)
    state = await get_state(session, context.tenant_id, profile)
    if state.version != data.expected_version:
        raise HTTPException(
            409,
            detail={
                "code": "interaction_version_conflict",
                "message": "Настройка уже изменена. Обновите её перед повтором.",
            },
        )
    if data.enabled:
        for product in ("crm", profile.product):
            await products.ensure_product_active(session, context.tenant_id, product)
    if state.enabled == data.enabled:
        return await get_info(session, context.tenant_id, profile)
    updated = state.model_copy(
        update={
            "enabled": data.enabled,
            "version": uuid4(),
            "enabled_at": datetime.now(UTC) if data.enabled else state.enabled_at,
        }
    )
    await write_state(session, context, updated, profile)
    await audit.record(
        session,
        "interaction.configured",
        tenant_id=context.tenant_id,
        actor_id=context.user_id,
        details={
            "code": profile.code,
            "enabled": data.enabled,
            "version": str(updated.version),
        },
    )
    await session.commit()
    return await get_info(session, context.tenant_id, profile)


async def write_state(
    session: AsyncSession,
    context: TenantContext,
    state: InteractionState,
    profile: InteractionProfile = TASK_PROFILE,
) -> None:
    """Сохраняет платформенную настройку в транзакции доверенного вызывающего модуля."""
    row = await session.get(TenantProductConfiguration, (context.tenant_id, profile.product))
    if row is None:
        row = TenantProductConfiguration(
            tenant_id=context.tenant_id, product_code=profile.product, configuration={}
        )
        session.add(row)
    configuration = dict(row.configuration)
    settings = platform_namespace(configuration)
    settings[profile.code] = state.model_dump(mode="json")
    configuration[PLATFORM_INTERACTIONS_KEY] = settings
    row.configuration = configuration
    row.updated_by = context.user_id


def platform_namespace(configuration: dict[str, object]) -> dict[str, object]:
    value = configuration.get(PLATFORM_INTERACTIONS_KEY, {})
    if not isinstance(value, dict) or not all(isinstance(key, str) for key in value):
        raise ValueError("Повреждено пространство настроек взаимодействий платформы")
    return cast(dict[str, object], dict(value))


def rule_profile(profile: InteractionProfile, rule_id: UUID) -> InteractionProfile:
    return replace(
        profile,
        code=f"{profile.code}.rule.{rule_id}",
        consumer=f"{profile.consumer}.rule.{rule_id}",
        rule_id=rule_id,
    )


async def list_rule_states(
    session: AsyncSession, tenant_id: UUID, profile: InteractionProfile
) -> list[tuple[InteractionProfile, InteractionState]]:
    row = await session.get(TenantProductConfiguration, (tenant_id, profile.product))
    if row is None:
        return []
    namespace = platform_namespace(row.configuration)
    prefix = profile.code + ".rule."
    result = []
    for key in sorted(namespace):
        if key.startswith(prefix):
            selected = rule_profile(profile, UUID(key[len(prefix) :]))
            state = InteractionState.model_validate(namespace[key])
            if state.designer.draft.trigger != profile.definition().trigger or (
                state.designer.published
                and state.designer.published.trigger != profile.definition().trigger
            ):
                raise ValueError("Правило относится к другому сценарию.")
            result.append((selected, state))
    return result


class RuleCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=80)


async def create_rule(
    session: AsyncSession, context: TenantContext, data: RuleCreate, profile: InteractionProfile
) -> dict[str, object]:
    if not has_permission(context.role_code, "product.manage"):
        raise HTTPException(403, detail="Нет права управления продуктами.")
    installations = await products._lock_tenant_installations(session, context.tenant_id)
    if profile.product not in installations:
        raise HTTPException(409, detail="Сначала установите продукт.")
    rules = await list_rule_states(session, context.tenant_id, profile)
    if len(rules) >= 20:
        raise HTTPException(409, detail="Допускается не более 20 дополнительных правил сценария.")
    identifier = uuid4()
    selected = rule_profile(profile, identifier)
    definition = profile.definition().model_copy(update={"name": data.name})
    await write_state(
        session, context, InteractionState(designer=DesignerState(draft=definition)), selected
    )
    await audit.record(
        session,
        "automation.rule_created",
        tenant_id=context.tenant_id,
        actor_id=context.user_id,
        details={"code": selected.code, "rule_id": str(identifier)},
    )
    await session.commit()
    return {"id": identifier, "name": data.name, "enabled": False}
