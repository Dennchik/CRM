from app.modules.product_registry.manifests import CRM_MANIFEST, TASKS_MANIFEST
from app.modules.product_registry.registry import register_product
from app.modules.relationships.providers import (
    CompanyProvider,
    ContactProvider,
    DealProvider,
    LeadProvider,
    TaskProvider,
)


def register_builtin_products() -> None:
    """Регистрирует только доверенные продукты, поставляемые вместе с приложением."""
    register_product(
        CRM_MANIFEST,
        providers=(DealProvider(), CompanyProvider(), ContactProvider(), LeadProvider()),
    )
    register_product(TASKS_MANIFEST, providers=(TaskProvider(),))
