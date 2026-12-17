import uuid

from httpx import AsyncClient
from sqlalchemy import select

from app.core.database import get_session_factory
from app.core.security import create_access_token, hash_password
from app.modules.audit.models import AuditLog
from app.modules.identity_access.models import Membership, User
from app.modules.identity_access.service import authenticate
from tests.test_auth import REGISTER_PAYLOAD

COMPANY_PAYLOAD = {
    "name": "Ромашка",
    "website": "https://romashka.example",
    "phone": "+7 900 000-00-00",
    "email": "info@romashka.example",
    "comment": "Первая компания",
}


async def _owner(client: AsyncClient) -> tuple[str, str]:
    response = await client.post("/api/v1/auth/register", json=REGISTER_PAYLOAD)
    token = response.json()["access_token"]
    me = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    return token, me.json()["memberships"][0]["tenant_id"]


def _headers(token: str, tenant_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", "X-Tenant-ID": tenant_id}


async def _member_token(tenant_id: str, email: str, role_code: str) -> str:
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


async def test_company_crud_and_audit(client: AsyncClient) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)

    created = await client.post("/api/v1/companies", json=COMPANY_PAYLOAD, headers=headers)
    assert created.status_code == 201
    company = created.json()
    assert company["name"] == COMPANY_PAYLOAD["name"]
    assert company["tenant_id"] == tenant_id
    company_id = company["id"]

    listed = await client.get("/api/v1/companies", headers=headers)
    assert listed.status_code == 200
    body = listed.json()
    assert set(body) == {"items", "total", "limit", "offset"}
    assert body["total"] == 1

    fetched = await client.get(f"/api/v1/companies/{company_id}", headers=headers)
    assert fetched.status_code == 200
    assert fetched.json()["email"] == COMPANY_PAYLOAD["email"]

    patched = await client.patch(
        f"/api/v1/companies/{company_id}", json={"name": "Ромашка Плюс"}, headers=headers
    )
    assert patched.status_code == 200
    assert patched.json()["name"] == "Ромашка Плюс"
    assert patched.json()["phone"] == COMPANY_PAYLOAD["phone"]

    deleted = await client.delete(f"/api/v1/companies/{company_id}", headers=headers)
    assert deleted.status_code == 204
    assert (await client.get("/api/v1/companies", headers=headers)).json()["total"] == 0

    async with get_session_factory()() as session:
        actions = list(
            await session.scalars(
                select(AuditLog.action)
                .where(AuditLog.tenant_id == uuid.UUID(tenant_id))
                .order_by(AuditLog.created_at)
            )
        )
    assert "company.created" in actions
    assert "company.updated" in actions
    assert "company.deleted" in actions


async def test_company_validation(client: AsyncClient) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)

    empty = await client.post("/api/v1/companies", json={"name": ""}, headers=headers)
    assert empty.status_code == 422

    long_name = await client.post(
        "/api/v1/companies", json={"name": "я" * 201}, headers=headers
    )
    assert long_name.status_code == 422

    bad_email = await client.post(
        "/api/v1/companies", json={"name": "Тест", "email": "not-an-email"}, headers=headers
    )
    assert bad_email.status_code == 422


async def test_company_tenant_isolation(client: AsyncClient) -> None:
    token_a, tenant_a = await _owner(client)
    created = await client.post(
        "/api/v1/companies", json=COMPANY_PAYLOAD, headers=_headers(token_a, tenant_a)
    )
    company_id = created.json()["id"]

    other = await client.post(
        "/api/v1/auth/register",
        json={
            **REGISTER_PAYLOAD,
            "organization_slug": "other-org",
            "email": "other@example.com",
        },
    )
    token_b = other.json()["access_token"]
    me_b = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token_b}"})
    tenant_b = me_b.json()["memberships"][0]["tenant_id"]
    headers_b = _headers(token_b, tenant_b)

    assert (await client.get("/api/v1/companies", headers=headers_b)).json()["total"] == 0
    fetched_b = await client.get(f"/api/v1/companies/{company_id}", headers=headers_b)
    assert fetched_b.status_code == 404
    assert (
        await client.patch(
            f"/api/v1/companies/{company_id}", json={"name": "Взлом"}, headers=headers_b
        )
    ).status_code == 404
    assert (
        await client.delete(f"/api/v1/companies/{company_id}", headers=headers_b)
    ).status_code == 404


async def test_company_permissions(client: AsyncClient) -> None:
    _, tenant_id = await _owner(client)
    member_token = await _member_token(tenant_id, "member@example.com", "member")
    headers = _headers(member_token, tenant_id)

    created = await client.post("/api/v1/companies", json=COMPANY_PAYLOAD, headers=headers)
    assert created.status_code == 201
    company_id = created.json()["id"]

    assert (await client.get("/api/v1/companies", headers=headers)).status_code == 200
    patched = await client.patch(
        f"/api/v1/companies/{company_id}", json={"phone": "+7 900 111-11-11"}, headers=headers
    )
    assert patched.status_code == 200
    deleted = await client.delete(f"/api/v1/companies/{company_id}", headers=headers)
    assert deleted.status_code == 403
    assert deleted.json()["error"]["code"] == "permission_denied"


async def test_company_search_and_sorting(client: AsyncClient) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    await client.post("/api/v1/companies", json={"name": "Ромашка"}, headers=headers)
    await client.post("/api/v1/companies", json={"name": "Василёк"}, headers=headers)

    searched = await client.get("/api/v1/companies?search=ромаш", headers=headers)
    assert searched.status_code == 200
    assert searched.json()["total"] == 1
    assert searched.json()["items"][0]["name"] == "Ромашка"

    sorted_asc = await client.get(
        "/api/v1/companies?sort_by=name&order=asc", headers=headers
    )
    names = [item["name"] for item in sorted_asc.json()["items"]]
    assert names == ["Василёк", "Ромашка"]

    bad_sort = await client.get("/api/v1/companies?sort_by=comment", headers=headers)
    assert bad_sort.status_code == 422
    assert bad_sort.json()["error"]["code"] == "invalid_sort"
