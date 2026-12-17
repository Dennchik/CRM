import uuid

from httpx import AsyncClient
from sqlalchemy import select

from app.core.database import get_session_factory
from app.core.security import create_access_token, hash_password
from app.modules.audit.models import AuditLog
from app.modules.identity_access.models import Membership, User
from app.modules.identity_access.service import authenticate
from tests.test_auth import REGISTER_PAYLOAD

LEAD_PAYLOAD = {
    "title": "Заявка с сайта",
    "status": "new",
    "source": "Сайт",
    "comment": "Просят демо",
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


async def test_lead_crud_and_audit(client: AsyncClient) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)

    created = await client.post("/api/v1/leads", json=LEAD_PAYLOAD, headers=headers)
    assert created.status_code == 201
    lead = created.json()
    assert lead["status"] == "new"
    assert lead["company_name"] is None
    lead_id = lead["id"]

    listed = await client.get("/api/v1/leads", headers=headers)
    assert listed.status_code == 200
    assert listed.json()["total"] == 1

    patched = await client.patch(
        f"/api/v1/leads/{lead_id}", json={"status": "in_progress"}, headers=headers
    )
    assert patched.status_code == 200
    assert patched.json()["status"] == "in_progress"
    assert patched.json()["title"] == LEAD_PAYLOAD["title"]

    deleted = await client.delete(f"/api/v1/leads/{lead_id}", headers=headers)
    assert deleted.status_code == 204
    assert (await client.get("/api/v1/leads", headers=headers)).json()["total"] == 0

    async with get_session_factory()() as session:
        actions = list(
            await session.scalars(
                select(AuditLog.action)
                .where(AuditLog.tenant_id == uuid.UUID(tenant_id))
                .order_by(AuditLog.created_at)
            )
        )
    assert "lead.created" in actions
    assert "lead.updated" in actions
    assert "lead.deleted" in actions


async def test_lead_links_and_names(client: AsyncClient) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    company = await client.post("/api/v1/companies", json={"name": "Ромашка"}, headers=headers)
    contact = await client.post(
        "/api/v1/contacts", json={"full_name": "Иван Петров"}, headers=headers
    )

    created = await client.post(
        "/api/v1/leads",
        json={
            **LEAD_PAYLOAD,
            "company_id": company.json()["id"],
            "contact_id": contact.json()["id"],
        },
        headers=headers,
    )
    assert created.status_code == 201
    lead = created.json()
    assert lead["company_name"] == "Ромашка"
    assert lead["contact_name"] == "Иван Петров"

    card = await client.get(f"/api/v1/leads/{lead['id']}", headers=headers)
    assert card.json()["company_name"] == "Ромашка"


async def test_lead_validation_and_foreign_links(client: AsyncClient) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)

    bad_status = await client.post(
        "/api/v1/leads", json={"title": "Тест", "status": "unknown"}, headers=headers
    )
    assert bad_status.status_code == 422

    empty_title = await client.post("/api/v1/leads", json={"title": ""}, headers=headers)
    assert empty_title.status_code == 422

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
    foreign_company = await client.post(
        "/api/v1/companies", json={"name": "Чужая"}, headers=headers_b
    )

    denied = await client.post(
        "/api/v1/leads",
        json={"title": "Тест", "company_id": foreign_company.json()["id"]},
        headers=headers,
    )
    assert denied.status_code == 404
    assert denied.json()["error"]["code"] == "company_not_found"

    assert (await client.get("/api/v1/leads", headers=headers_b)).json()["total"] == 0


async def test_lead_permissions(client: AsyncClient) -> None:
    _, tenant_id = await _owner(client)
    member_token = await _member_token(tenant_id, "member@example.com", "member")
    headers = _headers(member_token, tenant_id)

    created = await client.post("/api/v1/leads", json=LEAD_PAYLOAD, headers=headers)
    assert created.status_code == 201
    lead_id = created.json()["id"]
    assert (await client.get("/api/v1/leads", headers=headers)).status_code == 200

    deleted = await client.delete(f"/api/v1/leads/{lead_id}", headers=headers)
    assert deleted.status_code == 403
    assert deleted.json()["error"]["code"] == "permission_denied"


async def test_lead_filters_and_sorting(client: AsyncClient) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    await client.post("/api/v1/leads", json={"title": "Заявка с сайта"}, headers=headers)
    await client.post(
        "/api/v1/leads",
        json={"title": "Входящий звонок", "status": "qualified"},
        headers=headers,
    )

    by_status = await client.get("/api/v1/leads?status=qualified", headers=headers)
    assert by_status.json()["total"] == 1
    assert by_status.json()["items"][0]["title"] == "Входящий звонок"

    searched = await client.get("/api/v1/leads?search=звонок", headers=headers)
    assert searched.json()["total"] == 1

    sorted_asc = await client.get("/api/v1/leads?sort_by=title&order=asc", headers=headers)
    titles = [item["title"] for item in sorted_asc.json()["items"]]
    assert titles == ["Входящий звонок", "Заявка с сайта"]

    bad_sort = await client.get("/api/v1/leads?sort_by=comment", headers=headers)
    assert bad_sort.status_code == 422
    assert bad_sort.json()["error"]["code"] == "invalid_sort"
