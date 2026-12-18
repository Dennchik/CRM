import uuid

from httpx import AsyncClient
from sqlalchemy import func, select

from app.core.database import get_session_factory
from app.modules.activities.models import Comment
from tests.test_auth import REGISTER_PAYLOAD
from tests.test_deals import _headers, _member_token, _owner


async def _deal_id(client: AsyncClient, headers: dict[str, str]) -> str:
    pipelines = await client.get("/api/v1/pipelines", headers=headers)
    stage_id = pipelines.json()["items"][0]["stages"][0]["id"]
    deal = await client.post(
        "/api/v1/deals", json={"title": "Контракт", "stage_id": stage_id}, headers=headers
    )
    return deal.json()["id"]


async def test_activity_feed_and_delete(client: AsyncClient) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    deal_id = await _deal_id(client, headers)

    created = await client.post(
        "/api/v1/activities",
        json={"kind": "call", "description": "Обсудили сроки", "deal_id": deal_id},
        headers=headers,
    )
    assert created.status_code == 201
    activity = created.json()
    assert activity["kind"] == "call"
    assert activity["author_name"] == "Владелец Организации"
    assert activity["deal_title"] == "Контракт"
    activity_id = activity["id"]

    feed = await client.get(f"/api/v1/activities?deal_id={deal_id}", headers=headers)
    assert feed.json()["total"] == 1

    by_kind = await client.get("/api/v1/activities?kind=email", headers=headers)
    assert by_kind.json()["total"] == 0

    bad_kind = await client.post(
        "/api/v1/activities", json={"kind": "fax", "description": "Тест"}, headers=headers
    )
    assert bad_kind.status_code == 422

    foreign = await client.post(
        "/api/v1/activities",
        json={"kind": "call", "description": "Тест", "deal_id": str(uuid.uuid4())},
        headers=headers,
    )
    assert foreign.status_code == 404
    assert foreign.json()["error"]["code"] == "deal_not_found"

    deleted = await client.delete(f"/api/v1/activities/{activity_id}", headers=headers)
    assert deleted.status_code == 204
    assert (await client.get("/api/v1/activities", headers=headers)).json()["total"] == 0

    member = await _member_token(tenant_id, "member-act@example.com", "member")
    member_headers = _headers(member, tenant_id)
    created_m = await client.post(
        "/api/v1/activities",
        json={"kind": "note", "description": "Заметка"},
        headers=member_headers,
    )
    assert created_m.status_code == 201
    denied = await client.delete(
        f"/api/v1/activities/{created_m.json()['id']}", headers=member_headers
    )
    assert denied.status_code == 403


async def test_comments_lifecycle(client: AsyncClient) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    deal_id = await _deal_id(client, headers)
    company = await client.post("/api/v1/companies", json={"name": "Ромашка"}, headers=headers)
    company_id = company.json()["id"]

    created = await client.post(
        "/api/v1/comments",
        json={"body": "Клиент просит скидку", "deal_id": deal_id},
        headers=headers,
    )
    assert created.status_code == 201
    comment = created.json()
    assert comment["author_name"] == "Владелец Организации"
    assert comment["deal_id"] == deal_id
    comment_id = comment["id"]

    listing = await client.get(f"/api/v1/comments?deal_id={deal_id}", headers=headers)
    assert listing.json()["total"] == 1

    company_comment = await client.post(
        "/api/v1/comments",
        json={"body": "Звонок из рекламы", "company_id": company_id},
        headers=headers,
    )
    assert company_comment.status_code == 201

    # Ровно одна сущность: две — 422 (валидация Pydantic), ноль — 422 (область списка).
    two_targets = await client.post(
        "/api/v1/comments",
        json={"body": "Тест", "deal_id": deal_id, "company_id": company_id},
        headers=headers,
    )
    assert two_targets.status_code == 422

    no_scope = await client.get("/api/v1/comments", headers=headers)
    assert no_scope.status_code == 422
    assert no_scope.json()["error"]["code"] == "comment_scope_required"

    removed = await client.delete(f"/api/v1/comments/{comment_id}", headers=headers)
    assert removed.status_code == 204
    again = await client.delete(f"/api/v1/comments/{comment_id}", headers=headers)
    assert again.status_code == 404
    assert again.json()["error"]["code"] == "comment_not_found"

    # Удаление сделки каскадно снимает её комментарии.
    assert (await client.delete(f"/api/v1/deals/{deal_id}", headers=headers)).status_code == 204
    async with get_session_factory()() as session:
        leftovers = await session.scalar(
            select(func.count()).select_from(Comment).where(Comment.deal_id == uuid.UUID(deal_id))
        )
    assert leftovers == 0


async def test_comments_tenant_isolation(client: AsyncClient) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    deal_id = await _deal_id(client, headers)
    created = await client.post(
        "/api/v1/comments", json={"body": "Тайна", "deal_id": deal_id}, headers=headers
    )
    comment_id = created.json()["id"]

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

    assert (await client.get(f"/api/v1/comments?deal_id={deal_id}", headers=headers_b)).json()[
        "total"
    ] == 0
    assert (
        await client.delete(f"/api/v1/comments/{comment_id}", headers=headers_b)
    ).status_code == 404
