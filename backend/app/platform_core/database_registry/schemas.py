from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class TDMRestoreRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    backup_operation_id: UUID


class TDMMoveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_cluster_id: UUID


class TDMDecommissionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    backup_operation_id: UUID
    approval_reference: str = Field(min_length=8, max_length=160)
    retention_confirmed: Literal[True]
    legal_hold_cleared: Literal[True]
    source_database: bool = False


class TDMOperationResponse(BaseModel):
    id: UUID
    tenant_id: UUID
    placement_id: UUID
    operation_type: str
    status: str
    attempt_count: int
    max_attempts: int
    requested_by: UUID | None
    correlation_id: UUID | None
    error_code: str | None
    error_message: str | None
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None

    @classmethod
    def from_operation(cls, operation: object) -> "TDMOperationResponse":
        return cls.model_validate(operation, from_attributes=True)
