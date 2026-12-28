"""Сервисы глобального каталога продуктов Platform Core."""

from app.platform_core.product_registry.registry import list_product_manifests
from app.platform_core.product_registry.schemas import ProductCatalogResponse


async def list_catalog() -> list[ProductCatalogResponse]:
    """Возвращает глобальный каталог доверенных продуктов платформы."""
    return [ProductCatalogResponse.from_manifest(item) for item in list_product_manifests()]
