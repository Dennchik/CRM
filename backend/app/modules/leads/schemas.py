from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

LeadStatus = Literal["new", "in_progress", "qualified", "converted", "rejected"]


class LeadCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    status: LeadStatus = "new"
    company_id: UUID | None = None
    contact_id: UUID | None = None
    source: str | None = Field(default=None, max_length=60)
    comment: str | None = Field(default=None, max_length=2000)


class LeadUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    status: LeadStatus | None = None
    company_id: UUID | None = None
    contact_id: UUID | None = None
    source: str | None = Field(default=None, max_length=60)
    comment: str | None = Field(default=None, max_length=2000)


class LeadResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    title: str
    status: str
    company_id: UUID | None
    company_name: str | None = None
    contact_id: UUID | None
    contact_name: str | None = None
    source: str | None
    comment: str | None
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None
    archived_by: UUID | None
