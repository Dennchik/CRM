"""Общие данные переписки, не принадлежащие конкретному бизнес-продукту."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator


class DiscussionMessageCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_message_id: UUID
    body: str = Field(min_length=1, max_length=4000)
    mention_ids: list[UUID] = Field(default_factory=list, max_length=20)

    @field_validator("mention_ids")
    @classmethod
    def unique_mentions(cls, value: list[UUID]) -> list[UUID]:
        if len(set(value)) != len(value):
            raise ValueError("Сотрудник уже указан в упоминаниях.")
        return value

    @field_validator("body")
    @classmethod
    def clean_body(cls, value: str) -> str:
        body = value.strip()
        if not body:
            raise ValueError("Напишите сообщение.")
        return body


class DiscussionMention(BaseModel):
    user_id: UUID
    name: str


class DiscussionReadInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    position: int = Field(ge=1, le=9_223_372_036_854_775_807)


class DiscussionAttention(BaseModel):
    read_position: int = 0
    unread_count: int = 0
    mention_count: int = 0


class DiscussionEntryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    position: int
    kind: Literal["message", "event"]
    author_id: UUID
    author_name: str | None
    body: str | None
    client_message_id: UUID | None
    event_code: str | None
    event_data: dict[str, Any]
    created_at: datetime
    mentions: list[DiscussionMention] = Field(default_factory=list)


class DiscussionPreview(BaseModel):
    kind: Literal["message", "event"]
    author_name: str | None
    body: str | None
    event_code: str | None
    event_data: dict[str, Any]
    created_at: datetime


class WorkspaceDiscussion(BaseModel):
    product_code: str
    id: UUID
    kind: str
    title: str
    updated_at: datetime
    last_entry: DiscussionPreview | None = None
    unread_count: int = 0
    mention_count: int = 0


class DiscussionCursor(BaseModel):
    model_config = ConfigDict(extra="forbid")
    updated_at: AwareDatetime
    product_code: str = Field(min_length=1, max_length=64)
    kind: str = Field(min_length=1, max_length=32)
    id: UUID


class WorkspaceDiscussionPage(BaseModel):
    items: list[WorkspaceDiscussion]
    total: int
    next_cursor: str | None
