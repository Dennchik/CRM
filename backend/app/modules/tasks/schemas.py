from datetime import date, datetime
from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.modules.tasks.timeline_schemas import TaskTimelinePreview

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


class TaskTemplateCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=4000)
    status: TaskStatus = "open"
    priority: TaskPriority = "normal"

    @field_validator("name", "title")
    @classmethod
    def _clean_required(cls, value: str) -> str:
        clean = value.strip()
        if not clean:
            raise ValueError("Поле не может быть пустым.")
        return clean

    @field_validator("description")
    @classmethod
    def _clean_description(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None


class TaskTemplateUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=4000)
    status: TaskStatus | None = None
    priority: TaskPriority | None = None

    @model_validator(mode="after")
    def _reject_explicit_nulls(self) -> Self:
        for field in ("name", "title", "status", "priority"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"Поле {field} не может быть пустым.")
        return self

    @field_validator("name", "title")
    @classmethod
    def _clean_required(cls, value: str | None) -> str | None:
        if value is None:
            return None
        clean = value.strip()
        if not clean:
            raise ValueError("Поле не может быть пустым.")
        return clean

    @field_validator("description")
    @classmethod
    def _clean_description(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None


class TaskTemplateResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    name: str
    title: str
    description: str | None
    status: str
    priority: str
    created_at: datetime
    updated_at: datetime


class TaskCreate(BaseModel):
    project_id: UUID | None = None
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
    last_entry: TaskTimelinePreview | None = None
    unread_count: int = 0
    mention_count: int = 0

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
    archived_at: datetime | None
    archived_by: UUID | None
