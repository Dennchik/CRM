"""Контракты беседы; пользователя и организацию клиент не выбирает."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.platform_core.workspace.contracts import (
    DiscussionAttention,
    DiscussionEntryResponse,
    DiscussionPreview,
)


class DirectCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_id: UUID


class GroupCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=200)
    member_ids: list[UUID] = Field(min_length=1, max_length=49)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Укажите название группы.")
        return value.strip()

    @field_validator("member_ids")
    @classmethod
    def unique_members(cls, value: list[UUID]) -> list[UUID]:
        if len(set(value)) != len(value):
            raise ValueError("Участник указан повторно.")
        return value


class GroupRename(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=200)
    version: int = Field(ge=1)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Укажите название группы.")
        return value.strip()


class ChannelCreate(GroupCreate):
    member_ids: list[UUID] = Field(default_factory=list, max_length=49)


class ChannelRoleInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_id: UUID
    role: Literal["editor", "member"]
    version: int = Field(ge=1, strict=True)


class MemberInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_id: UUID


class ArchiveInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    archived: bool


class MemberResponse(BaseModel):
    user_id: UUID
    full_name: str
    role: Literal["owner", "editor", "member"]
    can_mention: bool


class ChatResponse(BaseModel):
    id: UUID
    kind: Literal["direct", "group", "channel"]
    title: str
    version: int
    updated_at: datetime
    is_archived: bool
    can_manage: bool
    can_send: bool
    can_claim_ownership: bool = False
    member_count: int
    last_entry: DiscussionPreview | None = None
    unread_count: int = 0
    mention_count: int = 0


class ChatEntryResponse(DiscussionEntryResponse):
    chat_id: UUID


class ChatTimelineResponse(BaseModel):
    items: list[ChatEntryResponse]
    has_more: bool
    can_send: bool
    attention: DiscussionAttention
