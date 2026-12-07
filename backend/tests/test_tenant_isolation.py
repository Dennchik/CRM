from httpx import AsyncClient
from sqlalchemy import update

from app.core.database import get_session_factory
from app.modules.identity_access.models import Membership


async def _register(client: AsyncClient, slug: str, email: str) -> tuple[str, str]:
    response = await client.post(
        "/api/v1/auth/register",
        json={
            "organization_name": f"Организация {slug}",
            "organization_slug": slug,
            "email": email,
            "password": "strong-password-123",
            "full_name": "Пользователь",
        },
    )
    assert response.status_code == 201
    token = response.json()["access_token"]

    me = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    tenant_id = me.json()["memberships"][0]["tenant_id"]
    return token, tenant_id


async def test_current_organization_with_own_tenant(client: AsyncClient) -> None:
    token, tenant_id = await _register(client, "org-a", "a@example.com")

    response = await client.get(
        "/api/v1/organizations/current",
        headers={"Authorization": f"Bearer {token}", "X-Tenant-ID": tenant_id},
    )

    assert response.status_code == 200
    assert response.json()["slug"] == "org-a"


async def test_foreign_tenant_denied(client: AsyncClient) -> None:
    token_a, _ = await _register(client, "org-a", "a@example.com")
    _, tenant_b = await _register(client, "org-b", "b@example.com")

    response = await client.get(
        "/api/v1/organizations/current",
        headers={"Authorization": f"Bearer {token_a}", "X-Tenant-ID": tenant_b},
    )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "tenant_access_denied"


async def test_missing_tenant_header(client: AsyncClient) -> None:
    token, _ = await _register(client, "org-a", "a@example.com")

    response = await client.get(
        "/api/v1/organizations/current", headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "tenant_context_required"


async def test_malformed_tenant_header(client: AsyncClient) -> None:
    token, _ = await _register(client, "org-a", "a@example.com")

    response = await client.get(
        "/api/v1/organizations/current",
        headers={"Authorization": f"Bearer {token}", "X-Tenant-ID": "not-a-uuid"},
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


async def test_inactive_membership_denied(client: AsyncClient) -> None:
    token, tenant_id = await _register(client, "org-a", "a@example.com")

    async with get_session_factory()() as session:
        await session.execute(update(Membership).values(is_active=False))
        await session.commit()

    response = await client.get(
        "/api/v1/organizations/current",
        headers={"Authorization": f"Bearer {token}", "X-Tenant-ID": tenant_id},
    )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "tenant_access_denied"
