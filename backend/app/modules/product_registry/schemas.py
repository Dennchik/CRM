from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from app.modules.product_registry.contracts import ProductManifest


class ProductDependencyResponse(BaseModel):
    code: str
    kind: Literal["platform", "product"]
    required: bool
    minimum_version: str | None = None


class ProductModuleResponse(BaseModel):
    module_code: str
    name: str
    version: str
    required: bool
    capabilities: list[str]
    permissions: list[str]


class ProductCatalogResponse(BaseModel):
    product_code: str
    name: str
    description: str
    version: str
    product_type: str
    platform_api_version: str
    platform_version_min: str
    platform_version_max: str | None
    dependencies: list[ProductDependencyResponse]
    permissions: list[str]
    capabilities: list[str]
    modules: list[ProductModuleResponse]
    publishes_events: list[str]
    subscribes_events: list[str]
    available: bool = True

    @classmethod
    def from_manifest(cls, manifest: ProductManifest) -> "ProductCatalogResponse":
        return cls(
            product_code=manifest.product_code,
            name=manifest.name,
            description=manifest.description,
            version=manifest.version,
            product_type=manifest.product_type,
            platform_api_version=manifest.platform_api_version,
            platform_version_min=manifest.platform_version_min,
            platform_version_max=manifest.platform_version_max,
            dependencies=[
                ProductDependencyResponse(
                    code=item.code,
                    kind=item.kind,
                    required=item.required,
                    minimum_version=item.minimum_version,
                )
                for item in manifest.dependencies
            ],
            permissions=list(manifest.permissions),
            capabilities=list(manifest.capabilities),
            modules=[
                ProductModuleResponse(
                    module_code=item.module_code,
                    name=item.name,
                    version=item.version,
                    required=item.required,
                    capabilities=list(item.capabilities),
                    permissions=list(item.permissions),
                )
                for item in manifest.modules
            ],
            publishes_events=list(manifest.publishes_events),
            subscribes_events=list(manifest.subscribes_events),
        )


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
