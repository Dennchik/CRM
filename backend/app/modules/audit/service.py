from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.query import apply_list_options
from app.core.schemas import ListQuery
from app.modules.audit.models import AuditLog


async def record(
    session: AsyncSession,
    action: str,
    *,
    actor_id: UUID | None = None,
    tenant_id: UUID | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    """Добавляет запись аудита в текущую транзакцию без самостоятельного commit."""
    session.add(AuditLog(action=action, actor_id=actor_id, tenant_id=tenant_id, details=details))


async def list_for_tenant(
    session: AsyncSession,
    tenant_id: UUID,
    query: ListQuery,
    action: str | None = None,
) -> tuple[list[AuditLog], int]:
    conditions = [AuditLog.tenant_id == tenant_id]
    if action is not None:
        conditions.append(AuditLog.action == action)
    statement = apply_list_options(
        select(AuditLog).where(*conditions),
        AuditLog,
        query,
        allowed_sort={"created_at", "action"},
        default_sort="created_at",
    )
    items = list(await session.scalars(statement))
    total = await session.scalar(select(func.count()).select_from(AuditLog).where(*conditions))
    return items, total or 0
