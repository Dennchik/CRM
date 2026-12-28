from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class MembershipResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    tenant_id: UUID
    role_code: str
    is_active: bool
    organization_name: str
    job_title: str | None = None
    department: str | None = None


class OrganizationMemberResponse(BaseModel):
    user_id: UUID
    full_name: str | None
    role_code: str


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
        full_name = " ".join(
            part for part in (self.first_name, self.last_name, self.middle_name) if part
        )
        if len(full_name) > 160:
            raise ValueError("Полное имя не должно превышать 160 символов.")
        return self
