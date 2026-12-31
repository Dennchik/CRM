"""Адаптер платформы: факт задач преобразуется в публичную команду управления клиентами."""

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.activities.contracts import CompletedTaskActivity
from app.modules.activities.service import record_task_completion_activity
from app.modules.audit import service as audit
from app.modules.events.errors import DeliveryDeferred
from app.modules.events.schemas import EventEnvelope
from app.modules.product_registry.interactions import INTERACTION_CODE, get_state
from app.modules.product_registry.service import ensure_product_active
from app.modules.tasks.contracts import TASK_COMPLETED, TASK_COMPLETED_SCHEMA, TaskCompletedFact


async def handle_task_completion(session: AsyncSession, event: EventEnvelope) -> None:
    if (
        event.event_type != TASK_COMPLETED
        or event.schema_version != TASK_COMPLETED_SCHEMA
        or event.producer != "tasks"
    ):
        raise ValueError("Не поддерживается версия или источник факта завершения задачи")
    fact = TaskCompletedFact.model_validate(event.payload)
    unavailable = False
    # Блокировки установок удерживаются до общей фиксации. Настройка не может
    # измениться между проверкой разрешения и записью результата.
    for product in ("crm", "tasks"):
        try:
            await ensure_product_active(session, event.tenant_id, product)
        except HTTPException as error:
            if error.status_code not in {403, 409}:
                raise
            unavailable = True
    state = await get_state(session, event.tenant_id)
    if not state.enabled or state.version != fact.interaction_version:
        await audit.record(
            session,
            "interaction.delivery_skipped",
            tenant_id=event.tenant_id,
            actor_id=fact.actor_id,
            details={
                "code": INTERACTION_CODE,
                "reason": "configuration_changed",
                "source_event_id": str(event.event_id),
                "task_id": str(fact.task_id),
            },
        )
        return
    if unavailable:
        raise DeliveryDeferred("product_unavailable")
    await record_task_completion_activity(
        session,
        event.tenant_id,
        CompletedTaskActivity(
            source_event_id=event.event_id,
            task_id=fact.task_id,
            task_title=fact.title,
            actor_id=fact.actor_id,
            completed_at=fact.completed_at,
            deal_id=fact.deal_id,
            company_id=fact.company_id,
            contact_id=fact.contact_id,
            lead_id=fact.lead_id,
        ),
    )
