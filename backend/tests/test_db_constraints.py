import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy.exc import IntegrityError

from app.core.database import get_session_factory
from app.modules.identity_access.models import Membership
from tests.test_auth import REGISTER_PAYLOAD


async def _register_ids(client: AsyncClient) -> tuple[uuid.UUID, uuid.UUID]:
    response = await client.post("/api/v1/auth/register", json=REGISTER_PAYLOAD)
    token = response.json()["access_token"]
    me = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    data = me.json()
    return uuid.UUID(data["id"]), uuid.UUID(data["memberships"][0]["tenant_id"])


async def test_membership_unique_per_tenant_and_user(client: AsyncClient) -> None:
    user_id, tenant_id = await _register_ids(client)

    async with get_session_factory()() as session:
        session.add(Membership(tenant_id=tenant_id, user_id=user_id, role_code="member"))
        with pytest.raises(IntegrityError, match="uq_memberships_tenant_user"):
            await session.flush()
        await session.rollback()


async def test_membership_requires_existing_organization(client: AsyncClient) -> None:
    user_id, _ = await _register_ids(client)

    async with get_session_factory()() as session:
        session.add(Membership(tenant_id=uuid.uuid4(), user_id=user_id, role_code="member"))
        with pytest.raises(IntegrityError):
            await session.flush()
        await session.rollback()
