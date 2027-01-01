"""Composition root: подключает поставляемые продукты к глобальному реестру Core."""

_registered = False


def register_builtin_products() -> None:
    global _registered
    if _registered:
        return

    from app.modules.relationships.providers import (
        CompanyProvider,
        ContactProvider,
        DealProvider,
        LeadProvider,
        TaskProvider,
    )
    from app.modules.warehouse.providers import (
        WarehouseDocumentProvider,
        WarehouseProductProvider,
        WarehouseProvider,
        WarehouseReservationProvider,
    )
    from app.platform_core.product_registry.manifests import (
        CRM_MANIFEST,
        MESSENGER_MANIFEST,
        TASKS_MANIFEST,
        WAREHOUSE_MANIFEST,
    )
    from app.platform_core.product_registry.registry import register_products

    register_products(
        (
            (
                CRM_MANIFEST,
                (DealProvider(), CompanyProvider(), ContactProvider(), LeadProvider()),
            ),
            (TASKS_MANIFEST, (TaskProvider(),)),
            (MESSENGER_MANIFEST, ()),
            (
                WAREHOUSE_MANIFEST,
                (
                    WarehouseProvider(),
                    WarehouseProductProvider(),
                    WarehouseDocumentProvider(),
                    WarehouseReservationProvider(),
                ),
            ),
        )
    )
    _registered = True
