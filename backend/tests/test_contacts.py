import uuid

from httpx import AsyncClient
from sqlalchemy import select

from app.core.database import get_session_factory
from app.core.security import create_access_token, hash_password
from app.modules.audit.models import AuditLog
from app.modules.identity_access.models import Membership, User
from app.modules.identity_access.service import authenticate
from tests.test_auth import REGISTER_PAYLOAD

CONTACT_PAYLOAD = {
    "full_name": "Иван Петров",
    "position": "Директор",
    "phone": "+7 900 111-11-11",
    "email": "ivan@romashka.example",
    "comment": "ЛПР",
}


async def _owner(client: AsyncClient) -> tuple[str, str]:
    response = await client.post("/api/v1/auth/register", json=REGISTER_PAYLOAD)
    token = response.json()["access_token"]
    me = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    return token, me.json()["memberships"][0]["tenant_id"]


def _headers(token: str, tenant_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", "X-Tenant-ID": tenant_id}


async def _company(client: AsyncClient, headers: dict[str, str], name: str = "Ромашка") -> str:
    created = await client.post("/api/v1/companies", json={"name": name}, headers=headers)
    return created.json()["id"]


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


async def test_contact_crud_and_audit(client: AsyncClient) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)

    created = await client.post("/api/v1/contacts", json=CONTACT_PAYLOAD, headers=headers)
    assert created.status_code == 201
    contact_id = created.json()["id"]
    assert created.json()["companies"] == []

    listed = await client.get("/api/v1/contacts", headers=headers)
    assert listed.status_code == 200
    assert listed.json()["total"] == 1

    patched = await client.patch(
        f"/api/v1/contacts/{contact_id}", json={"position": "Генеральный директор"}, headers=headers
    )
    assert patched.status_code == 200
    assert patched.json()["position"] == "Генеральный директор"
    assert patched.json()["phone"] == CONTACT_PAYLOAD["phone"]

    deleted = await client.delete(f"/api/v1/contacts/{contact_id}", headers=headers)
    assert deleted.status_code == 204
    assert (await client.get("/api/v1/contacts", headers=headers)).json()["total"] == 0

    async with get_session_factory()() as session:
        actions = list(
            await session.scalars(
                select(AuditLog.action)
                .where(AuditLog.tenant_id == uuid.UUID(tenant_id))
                .order_by(AuditLog.created_at)
            )
        )
    assert "contact.created" in actions
    assert "contact.updated" in actions
    assert "contact.deleted" in actions


async def test_contact_company_links(client: AsyncClient) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    company_id = await _company(client, headers)
    created = await client.post("/api/v1/contacts", json=CONTACT_PAYLOAD, headers=headers)
    contact_id = created.json()["id"]

    linked = await client.post(
        f"/api/v1/contacts/{contact_id}/companies",
        json={"company_id": company_id, "role": "Директор"},
        headers=headers,
    )
    assert linked.status_code == 201
    link = linked.json()
    assert link["company_name"] == "Ромашка"
    assert link["role"] == "Директор"

    duplicate = await client.post(
        f"/api/v1/contacts/{contact_id}/companies",
        json={"company_id": company_id},
        headers=headers,
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "contact_link_exists"

    card = await client.get(f"/api/v1/contacts/{contact_id}", headers=headers)
    assert card.json()["companies"][0]["company_id"] == company_id

    company_side = await client.get(f"/api/v1/contacts/by-company/{company_id}", headers=headers)
    assert company_side.status_code == 200
    assert company_side.json()[0]["contact_name"] == CONTACT_PAYLOAD["full_name"]

    unlinked = await client.delete(
        f"/api/v1/contacts/{contact_id}/companies/{link['id']}", headers=headers
    )
    assert unlinked.status_code == 204
    assert (await client.get(f"/api/v1/contacts/{contact_id}", headers=headers)).json()[
        "companies"
    ] == []

    missing = await client.delete(
        f"/api/v1/contacts/{contact_id}/companies/{link['id']}", headers=headers
    )
    assert missing.status_code == 404


async def test_contact_link_foreign_company_denied(client: AsyncClient) -> None:
    token_a, tenant_a = await _owner(client)
    headers_a = _headers(token_a, tenant_a)
    created = await client.post("/api/v1/contacts", json=CONTACT_PAYLOAD, headers=headers_a)
    contact_id = created.json()["id"]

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
    headers_b = _headers(token_b, me_b.json()["memberships"][0]["tenant_id"])
    foreign_company = await _company(client, headers_b, "Чужая компания")

    denied = await client.post(
        f"/api/v1/contacts/{contact_id}/companies",
        json={"company_id": foreign_company},
        headers=headers_a,
    )
    assert denied.status_code == 404
    assert denied.json()["error"]["code"] == "company_not_found"

    assert (await client.get("/api/v1/contacts", headers=headers_b)).json()["total"] == 0
    fetched_b = await client.get(f"/api/v1/contacts/{contact_id}", headers=headers_b)
    assert fetched_b.status_code == 404


async def test_contact_permissions(client: AsyncClient) -> None:
    _, tenant_id = await _owner(client)
    member_token = await _member_token(tenant_id, "member@example.com", "member")
    headers = _headers(member_token, tenant_id)

    created = await client.post("/api/v1/contacts", json=CONTACT_PAYLOAD, headers=headers)
    assert created.status_code == 201
    contact_id = created.json()["id"]
    assert (await client.get("/api/v1/contacts", headers=headers)).status_code == 200

    deleted = await client.delete(f"/api/v1/contacts/{contact_id}", headers=headers)
    assert deleted.status_code == 403
    assert deleted.json()["error"]["code"] == "permission_denied"


async def test_contact_search_and_sorting(client: AsyncClient) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    await client.post("/api/v1/contacts", json={"full_name": "Иван Петров"}, headers=headers)
    await client.post("/api/v1/contacts", json={"full_name": "Анна Сидорова"}, headers=headers)

    searched = await client.get("/api/v1/contacts?search=иван", headers=headers)
    assert searched.json()["total"] == 1

    sorted_asc = await client.get("/api/v1/contacts?sort_by=full_name&order=asc", headers=headers)
    names = [item["full_name"] for item in sorted_asc.json()["items"]]
    assert names == ["Анна Сидорова", "Иван Петров"]

    bad_sort = await client.get("/api/v1/contacts?sort_by=comment", headers=headers)
    assert bad_sort.status_code == 422
    assert bad_sort.json()["error"]["code"] == "invalid_sort"
