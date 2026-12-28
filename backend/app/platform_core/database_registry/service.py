"""Read-only lookup of verified tenant database placement in Platform Core."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.platform_core.database_registry.models import (
    DatabaseCluster,
    TenantDatabasePlacement,
)


class TenantDatabasePlacementError(RuntimeError):
    pass


async def get_ready_tenant_placement(
    session: AsyncSession, tenant_id: UUID
) -> tuple[TenantDatabasePlacement, DatabaseCluster]:
    statement = (
        select(TenantDatabasePlacement, DatabaseCluster)
        .join(DatabaseCluster, DatabaseCluster.id == TenantDatabasePlacement.cluster_id)
        .where(
            TenantDatabasePlacement.tenant_id == tenant_id,
            TenantDatabasePlacement.status == "ready",
            DatabaseCluster.is_active.is_(True),
        )
    )
    row = (await session.execute(statement)).one_or_none()
    if row is None:
        raise TenantDatabasePlacementError(
            "Для организации отсутствует готовое и активное размещение Tenant DB."
        )
    return row[0], row[1]
