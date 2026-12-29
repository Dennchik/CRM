"""Совместимый адаптер старого Identity Access API к Platform Core Identity."""

from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.audit import service as audit_service
from app.platform_core.identity import service as core_service
from app.platform_core.identity.models import User
from app.platform_core.identity.ports import IdentityAuditRecorder


class _TenantAuditRecorder:
    """Legacy adapter: сохраняет текущие security-события в tenant AuditLog."""

    async def record(
        self,
        session: AsyncSession,
        action: str,
        *,
        actor_id: UUID | None = None,
        tenant_id: UUID | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        await audit_service.record(
            session, action, actor_id=actor_id, tenant_id=tenant_id, details=details
        )


legacy_identity_audit_recorder: IdentityAuditRecorder = _TenantAuditRecorder()
_audit_recorder = legacy_identity_audit_recorder

PRESENCE_TIMEOUT = core_service.PRESENCE_TIMEOUT
is_online = core_service.is_online
update_presence = core_service.update_presence
get_active_membership = core_service.get_active_membership
list_memberships = core_service.list_memberships
update_profile = core_service.update_profile
list_organization_members = core_service.list_organization_members
ensure_active_member = core_service.ensure_active_member
get_member_avatar_key = core_service.get_member_avatar_key
create_session = core_service.create_session


async def authenticate(session: AsyncSession, email: str, password: str) -> tuple[User, str]:
    return await core_service.authenticate(
        session, email, password, audit_recorder=_audit_recorder
    )


async def rotate_session(session: AsyncSession, refresh_token: str) -> tuple[User, str]:
    return await core_service.rotate_session(
        session, refresh_token, audit_recorder=_audit_recorder
    )


async def revoke_session(session: AsyncSession, refresh_token: str) -> None:
    await core_service.revoke_session(
        session, refresh_token, audit_recorder=_audit_recorder
    )
