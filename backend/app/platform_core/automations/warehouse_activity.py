"""Адаптер платформы: неизменяемый складской факт → публичная команда активностей."""

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.activities.contracts import WarehouseDocumentActivity
from app.modules.activities.service import record_warehouse_document_activity
from app.modules.audit import service as audit
from app.modules.events.errors import DeliveryDeferred
from app.modules.events.schemas import EventEnvelope
from app.modules.product_registry.interactions import WAREHOUSE_PROFILE, get_state, rule_profile
from app.modules.product_registry.service import ensure_product_active
from app.modules.warehouse.events import DOCUMENT_SCHEMA, POSTED, REVERSED, WarehouseDocumentFact
from app.platform_core.automations.designer_contracts import explain


async def handle_warehouse_document(session: AsyncSession, event: EventEnvelope) -> None:
    if (
        event.producer != "warehouse"
        or event.schema_version not in {DOCUMENT_SCHEMA, 3}
        or event.event_type not in {POSTED, REVERSED}
    ):
        raise ValueError("Не поддерживается источник или версия складского факта.")
    fact = WarehouseDocumentFact.model_validate(event.payload)
    if (event.schema_version == 3) != (fact.rule_id is not None):
        raise ValueError("Версия факта не соответствует правилу.")
    profile = rule_profile(WAREHOUSE_PROFILE, fact.rule_id) if fact.rule_id else WAREHOUSE_PROFILE
    if fact.operation != ("posted" if event.event_type == POSTED else "reversed"):
        raise ValueError("Операция факта не соответствует событию.")
    unavailable = False
    for product in ("crm", "warehouse"):
        try:
            await ensure_product_active(session, event.tenant_id, product)
        except HTTPException as error:
            if error.status_code not in {403, 409}:
                raise
            unavailable = True
    state = await get_state(session, event.tenant_id, profile)
    explanation = None
    activities = []
    reason = None
    if not state.enabled or state.version != fact.interaction_version:
        reason = "configuration_changed"
    elif unavailable:
        raise DeliveryDeferred("product_unavailable")
    else:
        definition = state.designer.published or WAREHOUSE_PROFILE.definition()
        explanation = explain(
            definition, fact.number, {target.entity_type for target in fact.targets}
        )
        if not explanation.matched:
            reason = "conditions_not_met"
        else:
            activities = await record_warehouse_document_activity(
                session,
                event.tenant_id,
                WarehouseDocumentActivity(
                    source_event_id=event.event_id,
                    document_id=fact.document_id,
                    number=fact.number,
                    operation=fact.operation,
                    actor_id=fact.actor_id,
                    happened_at=fact.happened_at,
                    targets=[
                        target
                        for target in fact.targets
                        if target.entity_type in definition.targets
                    ],
                ),
            )
            if not activities:
                reason = "no_available_targets"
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
            if state.designer.published_revision and state.version == fact.interaction_version
            else None,
            "explanation": explanation.model_dump(mode="json") if explanation else None,
            "outcome": "created" if activities else "skipped",
            "reason": reason,
            "activity_id": str(activities[0]) if activities else None,
            "activity_ids": [str(value) for value in activities],
        },
    )
