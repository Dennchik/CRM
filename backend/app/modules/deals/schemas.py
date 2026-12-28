from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

DealStatus = Literal["open", "won", "lost"]
StageOutcome = Literal["won", "lost"]


class PipelineStageCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    outcome: StageOutcome | None = None


class PipelineStageUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    outcome: StageOutcome | None = None


class PipelineStageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    pipeline_id: UUID
    name: str
    position: int
    outcome: str | None
    created_at: datetime
    updated_at: datetime


class PipelineCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    # Пусто — воронка создаётся со стандартными этапами продаж.
    stages: list[PipelineStageCreate] | None = Field(default=None, max_length=30)


class PipelineUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=200)


class PipelineResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    name: str
    stages: list[PipelineStageResponse] = []
    created_at: datetime
    updated_at: datetime


class DealCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    stage_id: UUID
    amount: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    expected_close_date: date | None = None
    company_id: UUID | None = None
    contact_id: UUID | None = None
    lead_id: UUID | None = None
    comment: str | None = Field(default=None, max_length=2000)
    owner_id: UUID | None = None


class DealUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    stage_id: UUID | None = None
    amount: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    expected_close_date: date | None = None
    company_id: UUID | None = None
    contact_id: UUID | None = None
    lead_id: UUID | None = None
    comment: str | None = Field(default=None, max_length=2000)
    owner_id: UUID | None = None


class DealResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    title: str
    status: str
    stage_id: UUID
    stage_name: str | None = None
    pipeline_id: UUID | None = None
    pipeline_name: str | None = None
    amount: Decimal | None
    expected_close_date: date | None
    company_id: UUID | None
    company_name: str | None = None
    contact_id: UUID | None
    contact_name: str | None = None
    lead_id: UUID | None
    lead_title: str | None = None
    comment: str | None
    owner_id: UUID | None
    owner_name: str | None = None
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None
    archived_by: UUID | None


ParticipantRole = Literal["participant", "observer"]


class DealParticipantCreate(BaseModel):
    user_id: UUID
    role: ParticipantRole = "participant"


class DealParticipantResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    deal_id: UUID
    user_id: UUID
    role: str
    user_name: str | None = None
    created_at: datetime


class DealTransitionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    deal_id: UUID
    from_stage_id: UUID | None
    to_stage_id: UUID | None
    from_stage_name: str | None
    to_stage_name: str
    to_status: str
    actor_id: UUID | None
    actor_name: str | None
    created_at: datetime
