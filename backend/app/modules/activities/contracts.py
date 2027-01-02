"""Публичная команда продукта управления клиентами для доверенного взаимодействия."""

from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from app.modules.relationships.schemas import EntityReference


class CompletedTaskActivity(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    source_event_id: UUID
    task_id: UUID
    task_title: str = Field(min_length=1, max_length=200)
    actor_id: UUID
    completed_at: AwareDatetime
    deal_id: UUID | None = None
    company_id: UUID | None = None
    contact_id: UUID | None = None
    lead_id: UUID | None = None


class WarehouseDocumentActivity(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    source_event_id: UUID
    document_id: UUID
    number: str = Field(min_length=1, max_length=40)
    operation: Literal["posted", "reversed"]
    actor_id: UUID
    happened_at: AwareDatetime
    targets: list[EntityReference]
