"""Публичный неизменяемый контракт факта завершения задачи."""

from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

TASK_COMPLETED = "tasks.task.completed"
TASK_COMPLETED_SCHEMA = 2


class TaskCompletedFact(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    task_id: UUID
    title: str = Field(min_length=1, max_length=200)
    actor_id: UUID
    completed_at: AwareDatetime
    rule_id: UUID | None = None
    interaction_version: UUID
    deal_id: UUID | None = None
    company_id: UUID | None = None
    contact_id: UUID | None = None
    lead_id: UUID | None = None
