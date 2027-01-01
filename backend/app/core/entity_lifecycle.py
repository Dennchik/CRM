"""Общий контракт архивирования tenant-сущностей."""

from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenant import TenantContext
from app.modules.audit import service as audit_service
from app.modules.events.service import publish_event


class ArchivableEntity(Protocol):
    id: UUID
    archived_at: datetime | None
    archived_by: UUID | None


def ensure_entity_active(entity: ArchivableEntity, entity_type: str) -> None:
    if entity.archived_at is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "entity_archived",
                "message": "Архивный объект нельзя изменять или использовать в новых связях.",
                "entity_type": entity_type,
            },
        )


async def set_entity_archive_state(
    session: AsyncSession,
    context: TenantContext,
    entity: ArchivableEntity,
    *,
    entity_type: str,
    display_name: str,
    archived: bool,
) -> bool:
    """Меняет архивный статус идемпотентно; commit остаётся за доменным сервисом."""
    if archived == (entity.archived_at is not None):
        return False

    entity.archived_at = datetime.now(UTC) if archived else None
    entity.archived_by = context.user_id if archived else None
    await audit_service.record(
        session,
        f"{entity_type}.{'archived' if archived else 'restored'}",
        actor_id=context.user_id,
        tenant_id=context.tenant_id,
        details={
            "entity_id": str(entity.id),
            "display_name": display_name,
            "relationships_preserved": True,
        },
    )
    await publish_event(
        session,
        tenant_id=context.tenant_id,
        event_type="entity.archived" if archived else "entity.restored",
        producer="tasks" if entity_type in {"task", "project"} else "crm",
        payload={
            "product_code": "tasks" if entity_type in {"task", "project"} else "crm",
            "entity_type": entity_type,
            "entity_id": str(entity.id),
        },
    )
    await session.flush()
    return True
