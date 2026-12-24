from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

TaskStatus = Literal["open", "in_progress", "review", "deferred", "done", "canceled"]
TaskPriority = Literal["low", "normal", "high"]
TaskRole = Literal["doer", "helper", "assigner", "observer"]


class TaskNameInput(BaseModel):
    """Имя проекта или тега для get-or-create из списка задач."""

    name: str = Field(min_length=1, max_length=200)


class TagResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str


class TaskCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=4000)
    status: TaskStatus = "open"
    priority: TaskPriority = "normal"
    due_date: date | None = None
    time_spent_minutes: int = Field(default=0, ge=0, le=1_000_000)
    is_pinned: bool = False
    is_muted: bool = False
    owner_id: UUID | None = None
    helper_ids: list[UUID] = Field(default_factory=list)
    observer_ids: list[UUID] = Field(default_factory=list)
    deal_id: UUID | None = None
    company_id: UUID | None = None
    contact_id: UUID | None = None
    lead_id: UUID | None = None


class TaskUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=4000)
    status: TaskStatus | None = None
    priority: TaskPriority | None = None
    due_date: date | None = None
    time_spent_minutes: int | None = Field(default=None, ge=0, le=1_000_000)
    is_pinned: bool | None = None
    is_muted: bool | None = None
    owner_id: UUID | None = None
    helper_ids: list[UUID] | None = None
    observer_ids: list[UUID] | None = None
    deal_id: UUID | None = None
    company_id: UUID | None = None
    contact_id: UUID | None = None
    lead_id: UUID | None = None


class TaskResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    title: str
    description: str | None
    status: str
    priority: str
    due_date: date | None
    completed_at: datetime | None
    time_spent_minutes: int
    is_pinned: bool
    is_muted: bool
    owner_id: UUID | None
    owner_name: str | None = None
    creator_id: UUID | None
    creator_name: str | None = None
    helper_ids: list[UUID] = Field(default_factory=list)
    observer_ids: list[UUID] = Field(default_factory=list)
    deal_id: UUID | None
    deal_title: str | None = None
    project_id: UUID | None
    project_name: str | None = None
    tags: list[TagResponse] = Field(default_factory=list)
    company_id: UUID | None
    company_name: str | None = None
    contact_id: UUID | None
    contact_name: str | None = None
    lead_id: UUID | None
    lead_title: str | None = None
    created_at: datetime
    updated_at: datetime
