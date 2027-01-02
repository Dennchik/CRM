"""Неизменяемый публичный факт проведения или сторно складского документа."""

from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenant import TenantContext
from app.modules.events.service import publish_event
from app.modules.product_registry.interactions import WAREHOUSE_PROFILE, get_state, list_rule_states
from app.modules.relationships.schemas import EntityReference
from app.modules.relationships.snapshots import outgoing_target_snapshot
from app.modules.warehouse.stock_models import StockDocument

POSTED = "warehouse.document.posted.v1"
REVERSED = "warehouse.document.reversed.v1"
DOCUMENT_SCHEMA = 2


class WarehouseDocumentFact(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    document_id: UUID
    number: str = Field(min_length=1, max_length=40)
    operation: Literal["posted", "reversed"]
    document_kind: Literal["receipt", "issue", "transfer", "adjustment"]
    actor_id: UUID
    happened_at: AwareDatetime
    rule_id: UUID | None = None
    interaction_version: UUID
    reversal_id: UUID | None = None
    targets: list[EntityReference]

    @model_validator(mode="after")
    def matching_reversal(self) -> "WarehouseDocumentFact":
        if (self.operation == "reversed") != (self.reversal_id is not None):
            raise ValueError("Для сторно нужна ссылка на документ сторно.")
        return self

    @field_validator("targets")
    @classmethod
    def exact_targets(cls, values: list[EntityReference]) -> list[EntityReference]:
        seen = set()
        for value in values:
            key = (value.entity_type, value.entity_id)
            if (
                value.product_code != "crm"
                or value.entity_type not in {"company", "deal"}
                or key in seen
            ):
                raise ValueError("Нужны неповторяющиеся прямые ссылки на компании или сделки.")
            seen.add(key)
        return values


async def publish_document_change(
    session: AsyncSession,
    context: TenantContext,
    document: StockDocument,
    operation: Literal["posted", "reversed"],
    reversal_id: UUID | None = None,
) -> UUID:
    state = await get_state(session, context.tenant_id, WAREHOUSE_PROFILE)
    event_type = POSTED if operation == "posted" else REVERSED
    named = [
        (profile, current)
        for profile, current in await list_rule_states(
            session, context.tenant_id, WAREHOUSE_PROFILE
        )
        if current.enabled
    ]
    if not state.enabled and not named:
        return await publish_event(
            session,
            event_type=event_type,
            producer="warehouse",
            tenant_id=context.tenant_id,
            payload={"entity_id": str(document.id)},
        )
    targets = await outgoing_target_snapshot(
        session,
        context.tenant_id,
        EntityReference(product_code="warehouse", entity_type="document", entity_id=document.id),
        ("warehouse.document_company", "warehouse.document_deal"),
    )
    fact = WarehouseDocumentFact(
        document_id=document.id,
        number=document.number,
        document_kind=document.kind,
        operation=operation,
        actor_id=context.user_id,
        happened_at=document.posted_at if operation == "posted" else datetime.now(UTC),
        interaction_version=state.version or named[0][1].version,
        reversal_id=reversal_id,
        targets=targets,
    )
    for profile, current in named:
        selected = fact.model_copy(
            update={"interaction_version": current.version, "rule_id": profile.rule_id}
        )
        await publish_event(
            session,
            event_type=event_type,
            producer="warehouse",
            tenant_id=context.tenant_id,
            schema_version=3,
            payload=selected.model_dump(mode="json"),
            occurred_at=fact.happened_at,
        )
    if not state.enabled:
        return await publish_event(
            session,
            event_type=event_type,
            producer="warehouse",
            tenant_id=context.tenant_id,
            payload={"entity_id": str(document.id)},
        )
    return await publish_event(
        session,
        event_type=event_type,
        producer="warehouse",
        tenant_id=context.tenant_id,
        schema_version=DOCUMENT_SCHEMA,
        payload=fact.model_dump(mode="json", exclude={"rule_id"}),
        occurred_at=fact.happened_at,
    )
