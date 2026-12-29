"""Внешние контракты постоянных решений об удалении без реквизитов доступа."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field


class DecisionReason(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    reason: str = Field(min_length=8, max_length=1000)


class LegalHoldCreate(DecisionReason):
    reference: str = Field(min_length=8, max_length=160)


class DeletionApprovalCreate(LegalHoldCreate):
    backup_operation_id: UUID
    source_database: bool = False
    retention_not_before: AwareDatetime


class DeletionApprovalDecision(DecisionReason):
    decision: Literal["approve", "reject", "revoke"]


class LegalHoldResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    tenant_id: UUID
    reference: str
    reason: str
    created_by: UUID
    created_at: datetime
    released_by: UUID | None
    released_at: datetime | None
    release_reason: str | None


class DeletionTargetResponse(BaseModel):
    database_name: str
    database_cluster_id: UUID
    backup_operation_id: UUID
    backup_database_instance_id: UUID
    source_database: bool


class DeletionApprovalResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    tenant_id: UUID
    placement_id: UUID
    placement_version: int
    reference: str
    reason: str
    target: DeletionTargetResponse = Field(validation_alias="target_payload")
    status: str
    requested_by: UUID
    created_at: datetime
    retention_not_before: datetime
    expires_at: datetime
    approved_by: UUID | None
    approved_at: datetime | None
    approved_reason: str | None
    closed_by: UUID | None
    closed_at: datetime | None
    close_reason: str | None
    operation_id: UUID | None
    execution_started_at: datetime | None
