"""Операторский каталог организаций и размещений без реквизитов подключения."""

from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.platform_core.database_registry.models import DatabaseCluster, TenantDatabasePlacement
from app.platform_core.database_registry.schemas import (
    TDMTenantDatabasePage,
    TDMTenantDatabaseResponse,
)
from app.platform_core.identity.models import Organization


async def list_tenant_databases(
    session: AsyncSession,
    *,
    search: str | None,
    limit: int,
    offset: int,
    tenant_id: UUID | None = None,
) -> TDMTenantDatabasePage:
    conditions = []
    if tenant_id is not None:
        conditions.append(Organization.id == tenant_id)
    if search and search.strip():
        conditions.append(
            or_(
                Organization.name.icontains(search.strip(), autoescape=True),
                Organization.slug.icontains(search.strip(), autoescape=True),
            )
        )
    statement = (
        select(
            Organization.id.label("tenant_id"),
            Organization.name.label("organization_name"),
            Organization.slug.label("organization_slug"),
            Organization.is_active.label("organization_active"),
            TenantDatabasePlacement.id.label("placement_id"),
            TenantDatabasePlacement.status.label("placement_status"),
            TenantDatabasePlacement.database_name,
            TenantDatabasePlacement.cluster_id,
            DatabaseCluster.code.label("cluster_code"),
            DatabaseCluster.is_active.label("cluster_active"),
            TenantDatabasePlacement.updated_at,
        )
        .select_from(Organization)
        .outerjoin(TenantDatabasePlacement, TenantDatabasePlacement.tenant_id == Organization.id)
        .outerjoin(DatabaseCluster, DatabaseCluster.id == TenantDatabasePlacement.cluster_id)
        .where(*conditions)
        .order_by(func.lower(Organization.name), Organization.id)
        .limit(limit)
        .offset(offset)
    )
    rows = (await session.execute(statement)).mappings().all()
    total = await session.scalar(select(func.count()).select_from(Organization).where(*conditions))
    return TDMTenantDatabasePage(
        items=[TDMTenantDatabaseResponse.model_validate(row) for row in rows],
        total=total or 0,
        limit=limit,
        offset=offset,
    )
