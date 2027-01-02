"""Черновик и публикация процесса: конфигурация отдельно от неизменяемой истории аудита."""

from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenant import TenantContext
from app.modules.audit import service as audit
from app.modules.audit.models import AuditLog
from app.modules.events import monitoring
from app.modules.product_registry import interactions
from app.modules.product_registry import service as products
from app.platform_core.authorization.permissions import has_permission
from app.platform_core.automations.designer_contracts import DraftUpdate, PublishDraft

PUBLISHED_ACTION = "automation.process_published"
RESULT_ACTION = "automation.execution_finished"


async def locked_state(
    session: AsyncSession,
    context: TenantContext,
    profile: interactions.InteractionProfile = interactions.TASK_PROFILE,
) -> interactions.InteractionState:
    if not has_permission(context.role_code, "product.manage"):
        raise HTTPException(403, detail="Нужны права управления продуктами.")
    installations = await products._lock_tenant_installations(session, context.tenant_id)
    if profile.product not in installations:
        raise HTTPException(409, detail="Сначала установите продукт этого сценария.")
    return await interactions.get_state(session, context.tenant_id, profile)


async def save_draft(
    session: AsyncSession,
    context: TenantContext,
    data: DraftUpdate,
    profile: interactions.InteractionProfile = interactions.TASK_PROFILE,
) -> interactions.InteractionInfo:
    state = await locked_state(session, context, profile)
    if state.designer.draft_version != data.expected_draft_version:
        raise HTTPException(
            409, detail="Черновик изменён в другой вкладке. Обновите его перед сохранением."
        )
    if data.definition.trigger != profile.definition().trigger:
        raise HTTPException(422, detail="Схема относится к другому сценарию.")
    designer = state.designer.model_copy(
        update={"draft": data.definition, "draft_version": state.designer.draft_version + 1}
    )
    await interactions.write_state(
        session, context, state.model_copy(update={"designer": designer}), profile
    )
    await audit.record(
        session,
        "automation.draft_saved",
        tenant_id=context.tenant_id,
        actor_id=context.user_id,
        details={"code": profile.code, "draft_version": designer.draft_version},
    )
    await session.commit()
    return await interactions.get_info(session, context.tenant_id, profile)


async def publish_draft(
    session: AsyncSession,
    context: TenantContext,
    data: PublishDraft,
    profile: interactions.InteractionProfile = interactions.TASK_PROFILE,
) -> interactions.InteractionInfo:
    state = await locked_state(session, context, profile)
    if (
        state.designer.draft_version != data.expected_draft_version
        or state.version != data.expected_configuration_version
    ):
        raise HTTPException(
            409, detail="Черновик или включённость процесса изменились. Обновите настройки."
        )
    for product in ("crm", profile.product):
        await products.ensure_product_active(session, context.tenant_id, product)
    revision = uuid4()
    definition = state.designer.draft.model_copy(deep=True)
    designer = state.designer.model_copy(
        update={"published": definition, "published_revision": revision}
    )
    updated = state.model_copy(update={"designer": designer, "version": revision})
    await interactions.write_state(session, context, updated, profile)
    await audit.record(
        session,
        PUBLISHED_ACTION,
        tenant_id=context.tenant_id,
        actor_id=context.user_id,
        details={
            "code": profile.code,
            "revision_id": str(revision),
            "definition": definition.model_dump(mode="json"),
            "published_at": datetime.now(UTC).isoformat(),
        },
    )
    await session.commit()
    return await interactions.get_info(session, context.tenant_id, profile)


async def history(
    session: AsyncSession,
    tenant_id: UUID,
    limit: int,
    offset: int,
    profile: interactions.InteractionProfile = interactions.TASK_PROFILE,
) -> dict[str, object]:
    scope = (
        AuditLog.tenant_id == tenant_id,
        AuditLog.action == PUBLISHED_ACTION,
        AuditLog.details["code"].as_string() == profile.code,
    )
    total = await session.scalar(select(func.count()).select_from(AuditLog).where(*scope)) or 0
    rows = await session.scalars(
        select(AuditLog)
        .where(*scope)
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return {
        "total": total,
        "items": [
            {
                "id": row.id,
                "actor_id": row.actor_id,
                "created_at": row.created_at,
                "revision_id": (row.details or {}).get("revision_id"),
                "definition": (row.details or {}).get("definition"),
            }
            for row in rows
        ],
    }


async def trace(
    session: AsyncSession,
    tenant_id: UUID,
    delivery_id: UUID,
    profile: interactions.InteractionProfile = interactions.TASK_PROFILE,
) -> dict[str, object]:
    delivery = await monitoring.scoped_delivery(session, tenant_id, profile.consumer, delivery_id)
    if delivery is None:
        raise HTTPException(404, detail="Выполнение не найдено.")
    result = await session.scalar(
        select(AuditLog)
        .where(
            AuditLog.tenant_id == tenant_id,
            AuditLog.action == RESULT_ACTION,
            AuditLog.details["source_event_id"].as_string() == str(delivery.event_id),
            AuditLog.details["code"].as_string() == profile.code,
        )
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .limit(1)
    )
    details = result.details if result and result.details else {}
    return {
        "delivery_id": delivery.id,
        "event_id": delivery.event_id,
        "status": delivery.status,
        "revision_id": details.get("revision_id"),
        "outcome": details.get("outcome"),
        "reason": details.get("reason"),
        "activity_id": details.get("activity_id"),
        "activity_ids": details.get("activity_ids", []),
        "explanation": details.get("explanation"),
        "attempts": await monitoring.delivery_attempts(
            session, tenant_id, profile.consumer, delivery_id
        ),
    }
