from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenant import TenantContext
from app.platform_core.audit.service import identity_audit_recorder
from app.platform_core.authorization.permissions import ROLE_ADMIN, ROLE_OWNER
from app.platform_core.identity.errors import (
    OrganizationNotFoundError,
    OwnershipTransferConflictError,
)
from app.platform_core.identity.models import Membership, Organization, User


async def transfer_organization_ownership(
    session: AsyncSession,
    context: TenantContext,
    new_owner_user_id: UUID,
) -> None:
    """Atomically transfer ownership; the former owner remains an organization admin."""
    if new_owner_user_id == context.user_id:
        raise OwnershipTransferConflictError()

    organization = await session.scalar(
        select(Organization)
        .where(Organization.id == context.tenant_id, Organization.is_active.is_(True))
        .with_for_update()
    )
    if organization is None:
        raise OrganizationNotFoundError()

    memberships = list(
        await session.scalars(
            select(Membership)
            .where(Membership.tenant_id == context.tenant_id)
            .order_by(Membership.user_id)
            .with_for_update()
        )
    )
    current_owner = next(
        (
            membership
            for membership in memberships
            if membership.user_id == context.user_id
            and membership.role_code == ROLE_OWNER
            and membership.is_active
        ),
        None,
    )
    new_owner = next(
        (
            membership
            for membership in memberships
            if membership.user_id == new_owner_user_id and membership.is_active
        ),
        None,
    )
    owners = [
        membership
        for membership in memberships
        if membership.role_code == ROLE_OWNER and membership.is_active
    ]
    active_new_owner = await session.scalar(
        select(User.id)
        .where(User.id == new_owner_user_id, User.is_active.is_(True))
        .with_for_update()
    )
    if current_owner is None or len(owners) != 1:
        raise OwnershipTransferConflictError()
    if new_owner is None or active_new_owner is None:
        raise OwnershipTransferConflictError()

    # Free the partial unique owner index before promoting the new owner.
    # Both updates remain in the same transaction, so the transfer is atomic.
    current_owner.role_code = ROLE_ADMIN
    await session.flush()
    new_owner.role_code = ROLE_OWNER
    await identity_audit_recorder.record(
        session,
        "organization.ownership_transferred",
        actor_id=context.user_id,
        tenant_id=context.tenant_id,
        details={
            "previous_owner_user_id": str(context.user_id),
            "new_owner_user_id": str(new_owner_user_id),
            "previous_owner_role_after_transfer": ROLE_ADMIN,
        },
    )
    await session.commit()
