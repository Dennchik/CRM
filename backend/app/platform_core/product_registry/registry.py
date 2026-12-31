import hashlib
import json
import re
from dataclasses import asdict
from typing import Any

from app.platform_core.product_registry.contracts import (
    PLATFORM_INTERACTIONS_KEY,
    ProductManifest,
    RelationshipDefinition,
)

_PRODUCT_CODE = re.compile(r"[a-z][a-z0-9_]{1,63}\Z")
_VERSION = re.compile(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)\Z")
_SUPPORTED_PLATFORM_APIS = frozenset({"v1"})
_PLATFORM_DEPENDENCIES = frozenset(
    {
        "platform.identity",
        "platform.authorization",
        "platform.audit",
        "platform.events",
        "platform.relationships",
        "platform.configuration",
    }
)

_manifests: dict[str, ProductManifest] = {}
_providers: dict[tuple[str, str], object] = {}


def _version_tuple(value: str) -> tuple[int, int, int]:
    match = _VERSION.fullmatch(value)
    if match is None:
        raise ValueError(f"Некорректная semver-версия: {value}")
    return tuple(int(part) for part in match.groups())  # type: ignore[return-value]


def manifest_digest(manifest: ProductManifest) -> str:
    payload = json.dumps(
        asdict(manifest),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=lambda value: sorted(value) if isinstance(value, (set, frozenset)) else str(value),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def register_product(manifest: ProductManifest, *, providers: tuple[object, ...] = ()) -> None:
    """Регистрирует декларативный manifest и доверенные runtime providers."""
    if manifest.product_code in _manifests:
        raise ValueError(f"Продукт {manifest.product_code!r} зарегистрирован повторно")
    if not _PRODUCT_CODE.fullmatch(manifest.product_code):
        raise ValueError(f"Некорректный product_code: {manifest.product_code!r}")
    _version_tuple(manifest.version)
    _version_tuple(manifest.platform_version_min)
    if manifest.platform_version_max is not None:
        _version_tuple(manifest.platform_version_max)
    if manifest.platform_api_version not in _SUPPORTED_PLATFORM_APIS:
        raise ValueError(
            f"Продукт {manifest.product_code!r} требует неподдерживаемый Platform API "
            f"{manifest.platform_api_version!r}"
        )
    if len(set(manifest.permissions)) != len(manifest.permissions):
        raise ValueError(f"В manifest {manifest.product_code!r} повторяются permissions")
    navigation_codes = set()
    for item in manifest.navigation:
        if item.item_code in navigation_codes or not item.item_code.startswith(
            manifest.product_code + "."
        ):
            raise ValueError("Некорректный или повторяющийся ключ навигации продукта")
        if item.permission not in manifest.permissions:
            raise ValueError("Право пункта навигации не объявлено продуктом")
        if not item.route.startswith("/") or item.route.startswith("//") or "\\" in item.route:
            raise ValueError("Навигация продукта должна использовать внутренний маршрут")
        navigation_codes.add(item.item_code)
    if len(set(manifest.capabilities)) != len(manifest.capabilities):
        raise ValueError(f"В manifest {manifest.product_code!r} повторяются capabilities")
    if len({item.module_code for item in manifest.modules}) != len(manifest.modules):
        raise ValueError(f"В manifest {manifest.product_code!r} повторяются modules")
    if len({item.relation_code for item in manifest.relationship_definitions}) != len(
        manifest.relationship_definitions
    ):
        raise ValueError(f"В manifest {manifest.product_code!r} повторяются relationships")
    if any(field.key == PLATFORM_INTERACTIONS_KEY for field in manifest.configuration):
        raise ValueError("Имя конфигурации зарезервировано для взаимодействий платформы")
    if any(field.sensitive for field in manifest.configuration):
        raise ValueError(
            "Секретные параметры нельзя хранить в обычной tenant-конфигурации; "
            "для них требуется отдельное защищённое хранилище."
        )

    pending_providers: dict[tuple[str, str], object] = {}
    for provider in providers:
        product_code = getattr(provider, "product_code", None)
        entity_type = getattr(provider, "entity_type", None)
        if product_code != manifest.product_code or not isinstance(entity_type, str):
            raise ValueError(
                f"Provider должен принадлежать продукту {manifest.product_code!r} "
                "и объявлять entity_type"
            )
        key = (product_code, entity_type)
        if key in _providers or key in pending_providers:
            raise ValueError(f"Provider для {key!r} зарегистрирован повторно")
        pending_providers[key] = provider

    # Публикуем manifest и providers только после проверки всего набора.
    _manifests[manifest.product_code] = manifest
    _providers.update(pending_providers)


def register_products(
    registrations: tuple[tuple[ProductManifest, tuple[object, ...]], ...],
) -> None:
    """Атомарно регистрирует набор встроенных продуктов и проверяет общий каталог."""
    manifests_snapshot = _manifests.copy()
    providers_snapshot = _providers.copy()
    try:
        for manifest, providers in registrations:
            register_product(manifest, providers=providers)
        validate_registry()
    except Exception:
        _manifests.clear()
        _manifests.update(manifests_snapshot)
        _providers.clear()
        _providers.update(providers_snapshot)
        raise


def _validate_dependencies() -> None:
    graph: dict[str, set[str]] = {code: set() for code in _manifests}
    for manifest in _manifests.values():
        for dependency in manifest.dependencies:
            if dependency.kind == "platform":
                if dependency.code not in _PLATFORM_DEPENDENCIES:
                    raise ValueError(
                        f"Неизвестная platform dependency {dependency.code!r} "
                        f"в manifest {manifest.product_code!r}"
                    )
                continue
            if dependency.code not in _manifests:
                if dependency.required:
                    raise ValueError(
                        f"Не найден обязательный продукт {dependency.code!r} "
                        f"для {manifest.product_code!r}"
                    )
                continue
            if dependency.code == manifest.product_code:
                raise ValueError(f"Продукт {manifest.product_code!r} зависит от самого себя")
            graph[manifest.product_code].add(dependency.code)
            if dependency.minimum_version is not None:
                minimum = _version_tuple(dependency.minimum_version)
                actual = _version_tuple(_manifests[dependency.code].version)
                if actual < minimum:
                    raise ValueError(
                        f"{manifest.product_code!r} требует "
                        f"{dependency.code}>={dependency.minimum_version}, "
                        f"зарегистрирована версия {_manifests[dependency.code].version}"
                    )

    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(code: str) -> None:
        if code in visiting:
            raise ValueError(f"Обнаружен цикл зависимостей продуктов около {code!r}")
        if code in visited:
            return
        visiting.add(code)
        for dependency_code in graph[code]:
            visit(dependency_code)
        visiting.remove(code)
        visited.add(code)

    for code in graph:
        visit(code)


def validate_registry() -> None:
    """Проверяет совместимость платформы, зависимости и владение отношениями."""
    from app.core.config import get_settings

    platform_version = _version_tuple(get_settings().app_version)
    for manifest in _manifests.values():
        minimum = _version_tuple(manifest.platform_version_min)
        maximum = (
            _version_tuple(manifest.platform_version_max)
            if manifest.platform_version_max is not None
            else None
        )
        if platform_version < minimum or (maximum is not None and platform_version > maximum):
            raise RuntimeError(
                f"Продукт {manifest.product_code!r} версии {manifest.version} "
                f"несовместим с Crystal Platform {get_settings().app_version}"
            )
    module_codes: set[str] = set()
    relation_codes: set[str] = set()
    for manifest in _manifests.values():
        for module in manifest.modules:
            if module.module_code in module_codes:
                raise ValueError(f"Module code {module.module_code!r} зарегистрирован повторно")
            module_codes.add(module.module_code)
        for relationship in manifest.relationship_definitions:
            if relationship.relation_code in relation_codes:
                raise ValueError(
                    f"Relationship code {relationship.relation_code!r} зарегистрирован повторно"
                )
            relation_codes.add(relationship.relation_code)
            if relationship.owner_product != manifest.product_code:
                raise ValueError(
                    f"Отношение {relationship.relation_code!r} зарегистрировано "
                    "не в manifest продукта-владельца"
                )
            if relationship.source_product not in _manifests:
                raise ValueError(
                    f"Не зарегистрирован source product {relationship.source_product!r} "
                    f"для {relationship.relation_code!r}"
                )
            if relationship.target_product not in _manifests:
                raise ValueError(
                    f"Не зарегистрирован target product {relationship.target_product!r} "
                    f"для {relationship.relation_code!r}"
                )
            if (relationship.source_product, relationship.source_type) not in _providers:
                raise ValueError(f"Для {relationship.relation_code!r} отсутствует source provider")
            if (relationship.target_product, relationship.target_type) not in _providers:
                raise ValueError(f"Для {relationship.relation_code!r} отсутствует target provider")
    _validate_dependencies()


def list_product_manifests() -> list[ProductManifest]:
    return sorted(_manifests.values(), key=lambda item: item.product_code)


def get_product_manifest(product_code: str) -> ProductManifest | None:
    return _manifests.get(product_code)


def get_relationship_definition(relation_code: str) -> RelationshipDefinition | None:
    for manifest in _manifests.values():
        for definition in manifest.relationship_definitions:
            if definition.relation_code == relation_code:
                return definition
    return None


def list_relationship_definitions() -> list[RelationshipDefinition]:
    return [
        definition
        for manifest in sorted(_manifests.values(), key=lambda item: item.product_code)
        for definition in manifest.relationship_definitions
    ]


def get_product_provider(product_code: str, entity_type: str) -> Any | None:
    return _providers.get((product_code, entity_type))


def product_installation_order() -> list[ProductManifest]:
    """Возвращает продукты в порядке установки с учётом обязательных зависимостей."""
    ordered: list[ProductManifest] = []
    visited: set[str] = set()

    def visit(manifest: ProductManifest) -> None:
        if manifest.product_code in visited:
            return
        for dependency in manifest.dependencies:
            if dependency.kind == "product" and dependency.required:
                target = _manifests.get(dependency.code)
                if target is not None:
                    visit(target)
        visited.add(manifest.product_code)
        ordered.append(manifest)

    for manifest in list_product_manifests():
        visit(manifest)
    return ordered


def list_product_provider_keys() -> list[tuple[str, str]]:
    return sorted(_providers)
