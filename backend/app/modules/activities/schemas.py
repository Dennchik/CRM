from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

ActivityKind = Literal["call", "email", "meeting", "note", "other"]
CommentTargetType = Literal["deal", "company", "contact", "lead"]


class ActivityCreate(BaseModel):
    kind: ActivityKind
    description: str = Field(min_length=1, max_length=4000)
    happened_at: datetime | None = None
    deal_id: UUID | None = None
    company_id: UUID | None = None
    contact_id: UUID | None = None
    lead_id: UUID | None = None


class ActivityResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    kind: str
    description: str
    happened_at: datetime
    author_id: UUID | None
    author_name: str | None = None
    deal_id: UUID | None
    deal_title: str | None = None
    deal_title_snapshot: str | None = None
    company_id: UUID | None
    company_name: str | None = None
    company_name_snapshot: str | None = None
    contact_id: UUID | None
    contact_name: str | None = None
    contact_name_snapshot: str | None = None
    lead_id: UUID | None
    lead_title: str | None = None
    lead_title_snapshot: str | None = None
    created_at: datetime
    updated_at: datetime


class CommentCreate(BaseModel):
    body: str = Field(min_length=1, max_length=4000)
    deal_id: UUID | None = None
    company_id: UUID | None = None
    contact_id: UUID | None = None
    lead_id: UUID | None = None

    @model_validator(mode="after")
    def _exactly_one_target(self) -> "CommentCreate":
        targets = [self.deal_id, self.company_id, self.contact_id, self.lead_id]
        if sum(1 for value in targets if value is not None) != 1:
            raise ValueError("Укажите ровно одну сущность для комментария")
        return self


class CommentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    body: str
    author_id: UUID | None
    author_name: str | None
    deal_id: UUID | None
    company_id: UUID | None
    contact_id: UUID | None
    lead_id: UUID | None
    target_type: CommentTargetType | None = None
    target_name: str | None = None
    created_at: datetime
    updated_at: datetime
