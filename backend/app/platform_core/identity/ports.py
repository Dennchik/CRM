from typing import Any, Protocol
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession


class IdentityAuditRecorder(Protocol):
    """Порт записи security-событий без зависимости Core от Tenant Audit."""

    async def record(
        self,
        session: AsyncSession,
        action: str,
        *,
        actor_id: UUID | None = None,
        tenant_id: UUID | None = None,
        details: dict[str, Any] | None = None,
    ) -> None: ...
