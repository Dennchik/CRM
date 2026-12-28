"""Совместимый адаптер к глобальному Platform Core Product Registry."""

from typing import Any

from app.bootstrap.product_registry import register_builtin_products
from app.platform_core.product_registry.contracts import ProductManifest, RelationshipDefinition
from app.platform_core.product_registry.registry import (
    get_product_manifest as _get_product_manifest,
    get_product_provider as _get_product_provider,
    get_relationship_definition as _get_relationship_definition,
    list_product_manifests as _list_product_manifests,
    list_product_provider_keys as _list_product_provider_keys,
    list_relationship_definitions as _list_relationship_definitions,
    manifest_digest as _manifest_digest,
    product_installation_order as _product_installation_order,
    register_product as _register_product,
    validate_registry as _validate_registry,
)


def _ensure_registered() -> None:
    register_builtin_products()


def register_product(manifest: ProductManifest, *, providers: tuple[object, ...] = ()) -> None:
    _register_product(manifest, providers=providers)


def validate_registry() -> None:
    _ensure_registered()
    _validate_registry()


def manifest_digest(manifest: ProductManifest) -> str:
    return _manifest_digest(manifest)


def list_product_manifests() -> list[ProductManifest]:
    _ensure_registered()
    return _list_product_manifests()


def get_product_manifest(product_code: str) -> ProductManifest | None:
    _ensure_registered()
    return _get_product_manifest(product_code)


def get_relationship_definition(relation_code: str) -> RelationshipDefinition | None:
    _ensure_registered()
    return _get_relationship_definition(relation_code)


def list_relationship_definitions() -> list[RelationshipDefinition]:
    _ensure_registered()
    return _list_relationship_definitions()


def get_product_provider(product_code: str, entity_type: str) -> Any | None:
    _ensure_registered()
    return _get_product_provider(product_code, entity_type)


def product_installation_order() -> list[ProductManifest]:
    _ensure_registered()
    return _product_installation_order()


def list_product_provider_keys() -> list[tuple[str, str]]:
    _ensure_registered()
    return _list_product_provider_keys()
