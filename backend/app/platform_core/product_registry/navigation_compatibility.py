"""Совместимость ранее установленных манифестов при исправлении только меню."""

from dataclasses import replace

from app.platform_core.product_registry.contracts import ProductManifest, ProductNavigationItem
from app.platform_core.product_registry.registry import manifest_digest


def installation_manifest_matches(manifest: ProductManifest, installed_digest: str) -> bool:
    if installed_digest == manifest_digest(manifest):
        return True
    # Воспроизводится только известное прежнее описание меню. Все остальные
    # поля, включая зависимости, права, владение данными и версию, неизменны.
    navigation = manifest.navigation
    if manifest.product_code == "crm":
        navigation = tuple(
            item
            for item in navigation
            if item.item_code
            not in {
                "crm.pipelines",
                "crm.activities",
            }
        )
    elif manifest.product_code == "tasks":
        navigation = tuple(
            ProductNavigationItem(
                item.item_code, "Шаблоны задач", "/task-templates", item.permission
            )
            if item.item_code == "tasks.templates"
            else item
            for item in navigation
        )
    elif manifest.product_code == "warehouse":
        navigation = tuple(
            item
            for item in navigation
            if item.item_code
            in {
                "warehouse.warehouses",
                "warehouse.products",
            }
        )
    else:
        return False
    return installed_digest == manifest_digest(replace(manifest, navigation=navigation))
