from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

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
    session: AsyncSession, tenant_id: UUID, limit: int, offset: int
) -> tuple[list[AuditLog], int]:
    statement = (
        select(AuditLog)
        .where(AuditLog.tenant_id == tenant_id)
        .order_by(AuditLog.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    items = list(await session.scalars(statement))
    total = await session.scalar(
        select(func.count()).select_from(AuditLog).where(AuditLog.tenant_id == tenant_id)
    )
    return items, total or 0
