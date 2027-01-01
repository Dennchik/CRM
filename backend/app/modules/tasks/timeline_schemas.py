"""Публичный контракт переписки и безопасной ленты действий задачи."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class TaskMessageCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_message_id: UUID
    body: str = Field(min_length=1, max_length=4000)

    @field_validator("body")
    @classmethod
    def clean_body(cls, value: str) -> str:
        body = value.strip()
        if not body:
            raise ValueError("Напишите сообщение.")
        return body


class TaskTimelineEntryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    task_id: UUID
    position: int
    kind: Literal["message", "event"]
    author_id: UUID
    author_name: str | None
    body: str | None
    client_message_id: UUID | None
    event_code: str | None
    event_data: dict[str, Any]
    created_at: datetime


class TaskTimelineResponse(BaseModel):
    items: list[TaskTimelineEntryResponse]
    has_more: bool
    can_send: bool


class TaskTimelinePreview(BaseModel):
    kind: Literal["message", "event"]
    author_name: str | None
    body: str | None
    event_code: str | None
    event_data: dict[str, Any]
    created_at: datetime
