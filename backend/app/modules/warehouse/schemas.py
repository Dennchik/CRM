from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class WarehouseCreate(BaseModel):
    code: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=200)
    address: str | None = Field(default=None, max_length=500)
    description: str | None = Field(default=None, max_length=4000)


class WarehouseUpdate(BaseModel):
    code: str | None = Field(default=None, min_length=1, max_length=40)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    address: str | None = Field(default=None, max_length=500)
    description: str | None = Field(default=None, max_length=4000)


class WarehouseResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    tenant_id: UUID
    code: str
    name: str
    address: str | None
    description: str | None
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None
    archived_by: UUID | None


class WarehouseProductCreate(BaseModel):
    sku: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=200)
    unit: str = Field(default="шт.", min_length=1, max_length=24)
    barcode: str | None = Field(default=None, max_length=128)
    description: str | None = Field(default=None, max_length=4000)


class WarehouseProductUpdate(BaseModel):
    sku: str | None = Field(default=None, min_length=1, max_length=64)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    unit: str | None = Field(default=None, min_length=1, max_length=24)
    barcode: str | None = Field(default=None, max_length=128)
    description: str | None = Field(default=None, max_length=4000)


class WarehouseProductResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    tenant_id: UUID
    sku: str
    name: str
    unit: str
    barcode: str | None
    description: str | None
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None
    archived_by: UUID | None
