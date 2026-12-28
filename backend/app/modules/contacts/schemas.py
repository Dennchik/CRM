from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class ContactCreate(BaseModel):
    full_name: str = Field(min_length=1, max_length=200)
    position: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=40)
    email: EmailStr | None = None
    comment: str | None = Field(default=None, max_length=2000)


class ContactUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=200)
    position: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=40)
    email: EmailStr | None = None
    comment: str | None = Field(default=None, max_length=2000)


class ContactCompanyLinkCreate(BaseModel):
    company_id: UUID
    role: str | None = Field(default=None, max_length=60)


class ContactCompanyLinkResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    company_id: UUID
    company_name: str
    role: str | None


class CompanyContactLinkResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    contact_id: UUID
    contact_name: str
    role: str | None


class ContactResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    full_name: str
    position: str | None
    phone: str | None
    email: str | None
    comment: str | None
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None
    archived_by: UUID | None
    companies: list[ContactCompanyLinkResponse] = []
