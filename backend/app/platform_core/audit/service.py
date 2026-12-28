"""Platform Core audit recorder for identity/security transactions."""

from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.platform_core.audit.models import PlatformAuditLog


class PlatformIdentityAuditRecorder:
    async def record(
        self,
        session: AsyncSession,
        action: str,
        *,
        actor_id: UUID | None = None,
        tenant_id: UUID | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        session.add(
            PlatformAuditLog(
                action=action,
                actor_id=actor_id,
                tenant_id=tenant_id,
                details=details,
            )
        )


identity_audit_recorder = PlatformIdentityAuditRecorder()
