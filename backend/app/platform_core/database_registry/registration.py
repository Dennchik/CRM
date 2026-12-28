"""Порядок подготовки новой организации до её активации в Core."""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

if TYPE_CHECKING:
    from app.platform_core.database_registry.lifecycle import TenantDatabaseLifecycleService
    from app.platform_core.database_registry.models import DatabaseCluster, TenantDatabasePlacement
    from app.platform_core.database_registry.provisioner import TenantDatabaseProvisioner


async def provision_registration(
    provisioner: TenantDatabaseProvisioner,
    lifecycle: TenantDatabaseLifecycleService,
    cluster: DatabaseCluster,
    placement: TenantDatabasePlacement,
    *,
    owner_user_id: UUID,
) -> dict[str, object]:
    """Не допускает начальное заполнение до установки всех стартовых схем."""
    result = await provisioner.provision(cluster, placement)
    ready_products = await provisioner.provision_registration_products(cluster, placement)
    seeded = await lifecycle.seed_registration(
        cluster,
        placement,
        owner_user_id=owner_user_id,
        schema_ready_product_codes=ready_products,
    )
    return {
        "database_created": result.database_created,
        "installed_products": sorted(ready_products),
        **seeded,
    }
