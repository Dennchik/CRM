from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.platform_core.product_registry.schemas import (
    ProductCatalogResponse,
    ProductDependencyResponse,
    ProductModuleResponse,
)

__all__ = [
    "OrganizationProductResponse",
    "ProductCatalogResponse",
    "ProductConfigurationUpdate",
    "ProductDependencyResponse",
    "ProductModuleResponse",
]


class OrganizationProductResponse(BaseModel):
    product_code: str
    name: str
    description: str
    version: str
    product_type: str
    entitlement_status: Literal["granted", "revoked", "expired", "not_yet_valid", "not_granted"]
    installation_status: str | None = None
    manifest_current: bool
    can_install: bool
    can_activate: bool
    blockers: list[str]
    installed_at: datetime | None = None
    activated_at: datetime | None = None
    suspended_at: datetime | None = None
    disabled_at: datetime | None = None


class ProductConfigurationUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    configuration: dict[str, Any]


class ProductAccessResponse(BaseModel):
    product_code: str
    available: bool
    permissions: list[str]


class ProductNavigationResponse(BaseModel):
    item_code: str
    label: str
    route: str
    permission: str


class ParticipantProductResponse(ProductAccessResponse):
    name: str
    navigation: list[ProductNavigationResponse]
    capabilities: list[str] = Field(default_factory=list)
