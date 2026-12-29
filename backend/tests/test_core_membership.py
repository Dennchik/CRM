from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.v1.endpoints.organizations import router as organizations_router
from app.core.database import get_core_session_factory
from app.platform_core.authorization.permissions import (
    PERMISSION_MEMBERSHIP_MANAGE,
    ROLE_ADMIN,
    ROLE_MEMBER,
    ROLE_OWNER,
    has_permission,
)
from app.platform_core.identity.models import Membership, Organization, User
from app.platform_core.identity.service import get_active_membership


async def _create_organization_membership(
    *, role_code: str = ROLE_OWNER
) -> tuple[UUID, UUID, UUID]:
    tenant_id = uuid4()
    user_id = uuid4()
    async with get_core_session_factory()() as session, session.begin():
        organization = Organization(
            id=tenant_id,
            name="Membership integrity test",
            slug="membership-" + tenant_id.hex[:12],
        )
        user = User(
            id=user_id,
            email=f"membership-{user_id.hex[:12]}@example.com",
            full_name="Membership Test User",
            password_hash="unused-test-hash",
        )
        session.add_all([organization, user])
        await session.flush()
        membership = Membership(
            tenant_id=tenant_id,
            user_id=user_id,
            role_code=role_code,
        )
        session.add(membership)
        await session.flush()
    return tenant_id, user_id, membership.id


async def test_membership_role_and_active_state_are_organization_scoped(
    client: AsyncClient,
) -> None:
    first_tenant_id = uuid4()
    second_tenant_id = uuid4()
    user_id = uuid4()
    async with get_core_session_factory()() as session, session.begin():
        session.add_all(
            [
                Organization(
                    id=first_tenant_id,
                    name="First organization",
                    slug="first-" + first_tenant_id.hex[:12],
                ),
                Organization(
                    id=second_tenant_id,
                    name="Second organization",
                    slug="second-" + second_tenant_id.hex[:12],
                ),
                User(
                    id=user_id,
                    email=f"multi-org-{user_id.hex[:12]}@example.com",
                    full_name="Multi Organization User",
                    password_hash="unused-test-hash",
                ),
            ]
        )
        await session.flush()
        session.add_all(
            [
                Membership(
                    tenant_id=first_tenant_id, user_id=user_id, role_code=ROLE_OWNER
                ),
                Membership(
                    tenant_id=second_tenant_id, user_id=user_id, role_code=ROLE_MEMBER
                ),
            ]
        )

    async with get_core_session_factory()() as session:
        first = await get_active_membership(session, user_id, first_tenant_id)
        second = await get_active_membership(session, user_id, second_tenant_id)
        assert first is not None and first.role_code == ROLE_OWNER
        assert second is not None and second.role_code == ROLE_MEMBER
        assert has_permission(first.role_code, PERMISSION_MEMBERSHIP_MANAGE)
        assert not has_permission(second.role_code, PERMISSION_MEMBERSHIP_MANAGE)
        assert has_permission(ROLE_ADMIN, PERMISSION_MEMBERSHIP_MANAGE)
        assert not has_permission("unknown-role", PERMISSION_MEMBERSHIP_MANAGE)

    async with get_core_session_factory()() as session, session.begin():
        second_membership = await session.scalar(
            select(Membership).where(
                Membership.tenant_id == second_tenant_id,
                Membership.user_id == user_id,
            )
        )
        assert second_membership is not None
        second_membership.is_active = False

    async with get_core_session_factory()() as session:
        assert await get_active_membership(session, user_id, second_tenant_id) is None
        first = await get_active_membership(session, user_id, first_tenant_id)
        assert first is not None and first.role_code == ROLE_OWNER


def test_membership_physical_delete_is_not_exposed_by_organizations_api() -> None:
    assert not any(
        "DELETE" in route.methods and "/members/" in route.path
        for route in organizations_router.routes
    )


async def test_membership_is_unique_per_organization_and_user(
    client: AsyncClient,
) -> None:
    tenant_id, user_id, _membership_id = await _create_organization_membership()
    async with get_core_session_factory()() as session:
        session.add(
            Membership(tenant_id=tenant_id, user_id=user_id, role_code=ROLE_MEMBER)
        )
        with pytest.raises(IntegrityError):
            await session.flush()
        await session.rollback()


async def test_membership_database_rejects_invalid_role_and_owner_state(
    client: AsyncClient,
) -> None:
    tenant_id = uuid4()
    user_id = uuid4()
    async with get_core_session_factory()() as session, session.begin():
        session.add_all(
            [
                Organization(
                    id=tenant_id,
                    name="Role constraint organization",
                    slug="role-" + tenant_id.hex[:12],
                ),
                User(
                    id=user_id,
                    email=f"role-{user_id.hex[:12]}@example.com",
                    full_name="Role Constraint User",
                    password_hash="unused-test-hash",
                ),
            ]
        )

    async with get_core_session_factory()() as session:
        session.add(
            Membership(tenant_id=tenant_id, user_id=user_id, role_code="platform_admin")
        )
        with pytest.raises(IntegrityError):
            await session.flush()
        await session.rollback()

    owner_tenant_id, owner_user_id, _ = await _create_organization_membership()
    async with get_core_session_factory()() as session:
        owner = await session.scalar(
            select(Membership).where(
                Membership.tenant_id == owner_tenant_id,
                Membership.user_id == owner_user_id,
            )
        )
        assert owner is not None
        owner.is_active = False
        with pytest.raises(IntegrityError):
            await session.flush()
        await session.rollback()

    second_owner_id = uuid4()
    async with get_core_session_factory()() as session:
        session.add(
            User(
                id=second_owner_id,
                email=f"second-owner-{second_owner_id.hex[:12]}@example.com",
                full_name="Second Owner",
                password_hash="unused-test-hash",
            )
        )
        await session.flush()
        session.add(
            Membership(
                tenant_id=owner_tenant_id,
                user_id=second_owner_id,
                role_code=ROLE_OWNER,
            )
        )
        with pytest.raises(IntegrityError):
            await session.flush()
        await session.rollback()


async def test_user_and_organization_cannot_cascade_delete_membership(
    client: AsyncClient,
) -> None:
    tenant_id, user_id, _membership_id = await _create_organization_membership()

    async with get_core_session_factory()() as session:
        user = await session.get(User, user_id)
        assert user is not None
        await session.delete(user)
        with pytest.raises(IntegrityError):
            await session.flush()
        await session.rollback()

    async with get_core_session_factory()() as session:
        organization = await session.get(Organization, tenant_id)
        assert organization is not None
        await session.delete(organization)
        with pytest.raises(IntegrityError):
            await session.flush()
        await session.rollback()
