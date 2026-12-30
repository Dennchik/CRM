from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class TDMRestoreRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    backup_operation_id: UUID


class TDMMoveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_cluster_id: UUID


class TDMDecommissionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approval_id: UUID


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
    organization_name: str | None = None

    @classmethod
    def from_operation(cls, operation: object) -> "TDMOperationResponse":
        return cls.model_validate(operation, from_attributes=True)


class TDMTenantDatabaseResponse(BaseModel):
    tenant_id: UUID
    organization_name: str
    organization_slug: str
    organization_active: bool
    placement_id: UUID | None
    placement_status: str | None
    database_name: str | None
    cluster_id: UUID | None
    cluster_code: str | None
    cluster_active: bool | None
    updated_at: datetime | None


class TDMTenantDatabasePage(BaseModel):
    items: list[TDMTenantDatabaseResponse]
    total: int
    limit: int
    offset: int


class TDMClusterResponse(BaseModel):
    id: UUID
    code: str
    is_active: bool
