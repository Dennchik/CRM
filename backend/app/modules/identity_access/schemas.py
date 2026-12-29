from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.platform_core.identity.schemas import (
    MembershipResponse,
)
from app.platform_core.identity.schemas import (
    OrganizationMemberResponse as OrganizationMemberResponse,
)
from app.platform_core.identity.schemas import (
    ProfileUpdate as ProfileUpdate,
)


class RegisterRequest(BaseModel):
    organization_name: str = Field(min_length=2, max_length=160)
    organization_slug: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{2,79}$")
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=1, max_length=160)


class CreateOrganizationRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    organization_name: str = Field(min_length=2, max_length=160)
    organization_slug: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{2,79}$")


class OrganizationProvisioningResponse(BaseModel):
    id: UUID
    name: str
    slug: str
    provisioning_status: str = "provisioning"


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    provisioning_status: str | None = None


class MeResponse(BaseModel):
    id: UUID
    email: EmailStr
    full_name: str
    first_name: str | None = None
    last_name: str | None = None
    middle_name: str | None = None
    gender: str | None = None
    notification_language: str | None = None
    has_avatar: bool = False
    memberships: list[MembershipResponse]


class PresenceResponse(BaseModel):
    online: bool


class OrganizationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    slug: str


class MembershipDeactivationAssignmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    assignment_type: str
    entity_id: UUID
    role: str | None
    entity_title: str
    is_processed: bool
    new_assignee_id: UUID | None


class MembershipDeactivationNoticeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    member_name: str
    status: str
    created_at: datetime
    resolved_at: datetime | None
    assignments: list[MembershipDeactivationAssignmentResponse]


class MembershipAssignmentProcessRequest(BaseModel):
    new_assignee_id: UUID | None = None
