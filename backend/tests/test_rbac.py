import uuid

from httpx import AsyncClient
from sqlalchemy import update

from app.core.database import get_session_factory
from app.core.security import create_access_token, hash_password
from app.modules.identity_access.models import Membership, User
from app.modules.identity_access.service import authenticate
from tests.test_auth import REGISTER_PAYLOAD


async def _register_owner(client: AsyncClient) -> tuple[str, str]:
    response = await client.post("/api/v1/auth/register", json=REGISTER_PAYLOAD)
    token = response.json()["access_token"]
    me = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    return token, me.json()["memberships"][0]["tenant_id"]


async def _add_member(tenant_id: str, email: str, role_code: str) -> str:
    async with get_session_factory()() as session:
        user = User(
            email=email,
            password_hash=hash_password("member-password-123"),
            full_name="Участник",
        )
        session.add(user)
        await session.flush()
        session.add(
            Membership(tenant_id=uuid.UUID(tenant_id), user_id=user.id, role_code=role_code)
        )
        await session.commit()
        authenticated, _refresh = await authenticate(session, email, "member-password-123")

    return create_access_token(authenticated.id)


async def test_owner_can_view_audit(client: AsyncClient) -> None:
    token, tenant_id = await _register_owner(client)

    response = await client.get(
        "/api/v1/audit/logs",
        headers={"Authorization": f"Bearer {token}", "X-Tenant-ID": tenant_id},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["total"] >= 1
    assert body["items"][0]["action"] == "organization.registered"


async def test_member_cannot_view_audit(client: AsyncClient) -> None:
    _, tenant_id = await _register_owner(client)
    member_token = await _add_member(tenant_id, "member@example.com", "member")

    response = await client.get(
        "/api/v1/audit/logs",
        headers={"Authorization": f"Bearer {member_token}", "X-Tenant-ID": tenant_id},
    )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "permission_denied"


async def test_member_can_view_organization(client: AsyncClient) -> None:
    _, tenant_id = await _register_owner(client)
    member_token = await _add_member(tenant_id, "member@example.com", "member")

    response = await client.get(
        "/api/v1/organizations/current",
        headers={"Authorization": f"Bearer {member_token}", "X-Tenant-ID": tenant_id},
    )

    assert response.status_code == 200


async def test_unknown_role_denied(client: AsyncClient) -> None:
    _, tenant_id = await _register_owner(client)
    guest_token = await _add_member(tenant_id, "guest@example.com", "guest")

    audit = await client.get(
        "/api/v1/audit/logs",
        headers={"Authorization": f"Bearer {guest_token}", "X-Tenant-ID": tenant_id},
    )
    organization = await client.get(
        "/api/v1/organizations/current",
        headers={"Authorization": f"Bearer {guest_token}", "X-Tenant-ID": tenant_id},
    )

    assert audit.status_code == 403
    assert organization.status_code == 403


async def test_admin_can_view_audit(client: AsyncClient) -> None:
    _, tenant_id = await _register_owner(client)
    admin_token = await _add_member(tenant_id, "admin@example.com", "admin")

    response = await client.get(
        "/api/v1/audit/logs",
        headers={"Authorization": f"Bearer {admin_token}", "X-Tenant-ID": tenant_id},
    )

    assert response.status_code == 200


async def test_audit_is_tenant_scoped(client: AsyncClient) -> None:
    token_a, tenant_a = await _register_owner(client)
    other = await client.post(
        "/api/v1/auth/register",
        json={
            **REGISTER_PAYLOAD,
            "organization_slug": "other-org",
            "email": "other@example.com",
        },
    )
    token_b = other.json()["access_token"]

    response = await client.get(
        "/api/v1/audit/logs",
        headers={"Authorization": f"Bearer {token_b}", "X-Tenant-ID": tenant_a},
    )
    assert response.status_code == 403

    own = await client.get(
        "/api/v1/audit/logs",
        headers={"Authorization": f"Bearer {token_a}", "X-Tenant-ID": tenant_a},
    )
    assert own.status_code == 200
    assert all(item["tenant_id"] == tenant_a for item in own.json()["items"])


async def test_audit_pagination_validation(client: AsyncClient) -> None:
    token, tenant_id = await _register_owner(client)

    response = await client.get(
        "/api/v1/audit/logs?limit=0",
        headers={"Authorization": f"Bearer {token}", "X-Tenant-ID": tenant_id},
    )

    assert response.status_code == 422


async def test_role_change_takes_effect(client: AsyncClient) -> None:
    _, tenant_id = await _register_owner(client)
    member_token = await _add_member(tenant_id, "member@example.com", "member")

    async with get_session_factory()() as session:
        await session.execute(
            update(Membership)
            .where(Membership.tenant_id == uuid.UUID(tenant_id))
            .where(Membership.role_code == "member")
            .values(role_code="admin")
        )
        await session.commit()

    response = await client.get(
        "/api/v1/audit/logs",
        headers={"Authorization": f"Bearer {member_token}", "X-Tenant-ID": tenant_id},
    )

    assert response.status_code == 200
