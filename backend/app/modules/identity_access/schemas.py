from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator


class RegisterRequest(BaseModel):
    organization_name: str = Field(min_length=2, max_length=160)
    organization_slug: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{2,79}$")
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=1, max_length=160)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class MembershipResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    tenant_id: UUID
    role_code: str
    is_active: bool
    organization_name: str
    job_title: str | None = None
    department: str | None = None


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


class ProfileUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    first_name: str = Field(min_length=1, max_length=160)
    last_name: str = Field(default="", max_length=80)
    middle_name: str = Field(default="", max_length=80)
    job_title: str = Field(default="", max_length=160)
    department: str = Field(default="", max_length=160)
    gender: str = Field(default="", max_length=40)
    notification_language: str = Field(default="", max_length=80)

    @model_validator(mode="after")
    def validate_full_name(self) -> "ProfileUpdate":
        if (
            len(
                " ".join(
                    part for part in (self.first_name, self.last_name, self.middle_name) if part
                )
            )
            > 160
        ):
            raise ValueError("Общая длина имени не должна превышать 160 символов.")
        return self


class PresenceResponse(BaseModel):
    online: bool


class OrganizationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    slug: str


class OrganizationMemberResponse(BaseModel):
    user_id: UUID
    full_name: str | None
    role_code: str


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
