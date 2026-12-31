from dataclasses import dataclass
from typing import Literal

LifecyclePolicy = Literal["restrict", "preserve_tombstone", "detach"]
PLATFORM_INTERACTIONS_KEY = "__platform_interactions"


@dataclass(frozen=True, slots=True)
class RelationshipDefinition:
    relation_code: str
    definition_version: int
    owner_product: str
    source_product: str
    source_type: str
    target_product: str
    target_type: str
    source_label: str
    target_label: str
    storage: str
    source_max: int | None
    target_max: int | None
    allow_duplicates: bool = False
    allow_self_reference: bool = False
    metadata_fields: frozenset[str] = frozenset()
    source_delete_policy: LifecyclePolicy = "detach"
    target_delete_policy: LifecyclePolicy = "detach"


@dataclass(frozen=True, slots=True)
class ProductDependency:
    code: str
    kind: Literal["platform", "product"] = "platform"
    required: bool = True
    minimum_version: str | None = None


@dataclass(frozen=True, slots=True)
class ProductModuleManifest:
    module_code: str
    name: str
    version: str
    required: bool = True
    capabilities: tuple[str, ...] = ()
    permissions: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ProductConfigurationField:
    key: str
    value_type: Literal["string", "integer", "number", "boolean"]
    required: bool = False
    default: str | int | float | bool | None = None
    minimum: int | float | None = None
    maximum: int | float | None = None
    max_length: int | None = None
    sensitive: bool = False


@dataclass(frozen=True, slots=True)
class ProductNavigationItem:
    item_code: str
    label: str
    route: str
    permission: str


@dataclass(frozen=True, slots=True)
class ProductManifest:
    product_code: str
    name: str
    description: str
    version: str
    product_type: Literal[
        "business_product", "platform_service", "integration_adapter", "extension"
    ]
    platform_api_version: str
    platform_version_min: str
    platform_version_max: str | None
    dependencies: tuple[ProductDependency, ...]
    permissions: tuple[str, ...]
    capabilities: tuple[str, ...]
    modules: tuple[ProductModuleManifest, ...]
    publishes_events: tuple[str, ...] = ()
    subscribes_events: tuple[str, ...] = ()
    configuration: tuple[ProductConfigurationField, ...] = ()
    navigation: tuple[ProductNavigationItem, ...] = ()
    data_ownership: tuple[str, ...] = ()
    relationship_definitions: tuple[RelationshipDefinition, ...] = ()
    default_entitlement: bool = True
    default_install: bool = True
    default_activate: bool = True
