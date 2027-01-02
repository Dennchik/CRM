"""Адаптер платформы: факт задач преобразуется в публичную команду управления клиентами."""

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.activities.contracts import CompletedTaskActivity
from app.modules.activities.service import record_task_completion_activity
from app.modules.audit import service as audit
from app.modules.events.errors import DeliveryDeferred
from app.modules.events.schemas import EventEnvelope
from app.modules.product_registry.interactions import (
    TASK_PROFILE,
    get_state,
    rule_profile,
)
from app.modules.product_registry.service import ensure_product_active
from app.modules.tasks.contracts import TASK_COMPLETED, TASK_COMPLETED_SCHEMA, TaskCompletedFact
from app.platform_core.automations.designer_contracts import ProcessDefinition, explain


async def handle_task_completion(session: AsyncSession, event: EventEnvelope) -> None:
    if (
        event.event_type != TASK_COMPLETED
        or event.schema_version not in {TASK_COMPLETED_SCHEMA, 3}
        or event.producer != "tasks"
    ):
        raise ValueError("Не поддерживается версия или источник факта завершения задачи")
    fact = TaskCompletedFact.model_validate(event.payload)
    if (event.schema_version == 3) != (fact.rule_id is not None):
        raise ValueError("Версия факта не соответствует правилу.")
    profile = rule_profile(TASK_PROFILE, fact.rule_id) if fact.rule_id else TASK_PROFILE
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
    state = await get_state(session, event.tenant_id, profile)

    explanation = None

    async def finished(outcome: str, reason: str | None = None, activity_id: object = None) -> None:
        await audit.record(
            session,
            "automation.execution_finished",
            tenant_id=event.tenant_id,
            actor_id=fact.actor_id,
            details={
                "code": profile.code,
                "source_event_id": str(event.event_id),
                "configuration_version": str(fact.interaction_version),
                "revision_id": str(state.designer.published_revision)
                if state.version == fact.interaction_version and state.designer.published_revision
                else None,
                "explanation": explanation.model_dump(mode="json") if explanation else None,
                "outcome": outcome,
                "reason": reason,
                "activity_id": str(activity_id) if activity_id else None,
            },
        )

    if not state.enabled or state.version != fact.interaction_version:
        await audit.record(
            session,
            "interaction.delivery_skipped",
            tenant_id=event.tenant_id,
            actor_id=fact.actor_id,
            details={
                "code": profile.code,
                "reason": "configuration_changed",
                "source_event_id": str(event.event_id),
                "task_id": str(fact.task_id),
            },
        )
        await finished("skipped", "configuration_changed")
        return
    if unavailable:
        raise DeliveryDeferred("product_unavailable")
    definition = state.designer.published or ProcessDefinition()
    links = {
        kind
        for kind in ("company", "contact", "deal", "lead")
        if getattr(fact, f"{kind}_id") is not None
    }
    explanation = explain(definition, fact.title, links)
    if not explanation.matched:
        await finished("skipped", "conditions_not_met")
        return
    activity_id = await record_task_completion_activity(
        session,
        event.tenant_id,
        CompletedTaskActivity(
            source_event_id=event.event_id,
            task_id=fact.task_id,
            task_title=fact.title,
            actor_id=fact.actor_id,
            completed_at=fact.completed_at,
            deal_id=fact.deal_id if "deal" in definition.targets else None,
            company_id=fact.company_id if "company" in definition.targets else None,
            contact_id=fact.contact_id if "contact" in definition.targets else None,
            lead_id=fact.lead_id if "lead" in definition.targets else None,
        ),
    )
    await finished(
        "created" if activity_id else "skipped",
        None if activity_id else "no_available_targets",
        activity_id,
    )
