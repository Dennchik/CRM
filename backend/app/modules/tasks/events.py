"""Публичный факт завершения задачи и его неизменяемый минимальный снимок."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenant import TenantContext
from app.modules.events.service import publish_event
from app.modules.product_registry.interactions import TASK_PROFILE, get_state, list_rule_states
from app.modules.tasks.contracts import TASK_COMPLETED, TASK_COMPLETED_SCHEMA, TaskCompletedFact
from app.modules.tasks.models import Task


async def publish_task_completion(
    session: AsyncSession, context: TenantContext, task: Task
) -> UUID:
    named = await list_rule_states(session, context.tenant_id, TASK_PROFILE)
    for profile, current in named:
        if not current.enabled:
            continue
        assert task.completed_at is not None and current.version is not None
        snapshot = TaskCompletedFact(
            task_id=task.id,
            title=task.title,
            actor_id=context.user_id,
            completed_at=task.completed_at,
            interaction_version=current.version,
            rule_id=profile.rule_id,
            company_id=task.company_id,
            deal_id=task.deal_id,
            contact_id=task.contact_id,
            lead_id=task.lead_id,
        )
        await publish_event(
            session,
            tenant_id=context.tenant_id,
            event_type=TASK_COMPLETED,
            producer="tasks",
            schema_version=3,
            payload=snapshot.model_dump(mode="json"),
            occurred_at=task.completed_at,
        )
    state = await get_state(session, context.tenant_id)
    if not state.enabled:
        # Прежний контракт сохраняется для организаций без включённого взаимодействия.
        return await publish_event(
            session,
            tenant_id=context.tenant_id,
            event_type=TASK_COMPLETED,
            producer="tasks",
            payload={"task_id": str(task.id)},
        )
    assert state.version is not None and task.completed_at is not None
    fact = TaskCompletedFact(
        task_id=task.id,
        title=task.title,
        actor_id=context.user_id,
        completed_at=task.completed_at,
        interaction_version=state.version,
        deal_id=task.deal_id,
        company_id=task.company_id,
        contact_id=task.contact_id,
        lead_id=task.lead_id,
    )
    return await publish_event(
        session,
        tenant_id=context.tenant_id,
        event_type=TASK_COMPLETED,
        producer="tasks",
        schema_version=TASK_COMPLETED_SCHEMA,
        payload=fact.model_dump(mode="json", exclude={"rule_id"}),
        occurred_at=task.completed_at,
    )
