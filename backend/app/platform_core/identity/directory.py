"""Cross-database Identity contracts for tenant business services.

These functions open short-lived Platform Core sessions internally. Tenant
services never receive Core ORM objects or reuse a Tenant AsyncSession for
Membership/User queries.
"""

from collections.abc import Iterable
from uuid import UUID

from sqlalchemy import select

from app.core.database import get_core_session_factory
from app.platform_core.identity.errors import MemberNotFoundError
from app.platform_core.identity.models import Membership, User


async def get_user_names(tenant_id: UUID, user_ids: Iterable[UUID]) -> dict[UUID, str]:
    ids = set(user_ids)
    if not ids:
        return {}

    async with get_core_session_factory()() as session:
        rows = await session.execute(
            select(User.id, User.full_name)
            .join(Membership, Membership.user_id == User.id)
            .where(Membership.tenant_id == tenant_id, User.id.in_(ids))
        )
        return {user_id: full_name for user_id, full_name in rows.all()}


async def get_user_name(tenant_id: UUID, user_id: UUID) -> str | None:
    return (await get_user_names(tenant_id, (user_id,))).get(user_id)


async def get_active_user_names(tenant_id: UUID, user_ids: Iterable[UUID]) -> dict[UUID, str]:
    ids = set(user_ids)
    if not ids:
        return {}
    async with get_core_session_factory()() as session:
        rows = await session.execute(
            select(User.id, User.full_name)
            .join(Membership, Membership.user_id == User.id)
            .where(
                Membership.tenant_id == tenant_id,
                User.id.in_(ids),
                Membership.is_active.is_(True),
                User.is_active.is_(True),
            )
        )
        return {user_id: name for user_id, name in rows}


async def ensure_active_members(tenant_id: UUID, user_ids: Iterable[UUID]) -> None:
    requested = set(user_ids)
    if not requested:
        return

    async with get_core_session_factory()() as session:
        rows = await session.scalars(
            select(Membership.user_id)
            .join(User, User.id == Membership.user_id)
            .where(
                Membership.tenant_id == tenant_id,
                Membership.user_id.in_(requested),
                Membership.is_active.is_(True),
                User.is_active.is_(True),
            )
        )
        active_ids = set(rows.all())

    if active_ids != requested:
        raise MemberNotFoundError()


async def ensure_active_member(tenant_id: UUID, user_id: UUID) -> None:
    await ensure_active_members(tenant_id, (user_id,))
