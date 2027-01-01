"""Контракты управления проектом и его самостоятельного обсуждения."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.modules.tasks.timeline_schemas import (
    DiscussionEntryResponse,
    TaskAttention,
    TaskTimelinePreview,
)


class ProjectCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=4000)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Укажите название проекта.")
        return value.strip()

    @field_validator("description")
    @classmethod
    def clean_description(cls, value: str | None) -> str | None:
        return value.strip() or None if value else None


class ProjectVersion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=1)


class ProjectUpdate(ProjectCreate):
    version: int = Field(ge=1)


class ProjectResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    name: str
    description: str | None
    creator_id: UUID | None
    archived_at: datetime | None
    version: int
    task_count: int = 0
    updated_at: datetime
    last_entry: TaskTimelinePreview | None = None
    unread_count: int = 0
    mention_count: int = 0


class ProjectTaskInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task_id: UUID


class ProjectEntryResponse(DiscussionEntryResponse):
    # Проектная лента имеет собственный идентификатор контекста и не является задачей.
    project_id: UUID


class ProjectTimelineResponse(BaseModel):
    items: list[ProjectEntryResponse]
    has_more: bool
    can_send: bool
    attention: TaskAttention = Field(default_factory=TaskAttention)
