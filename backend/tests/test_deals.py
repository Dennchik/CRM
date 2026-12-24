import uuid
from decimal import Decimal

from httpx import AsyncClient
from sqlalchemy import func, select

from app.core.database import get_session_factory
from app.core.security import create_access_token, hash_password
from app.modules.audit.models import AuditLog
from app.modules.deals.models import DealParticipant, DealTransition
from app.modules.identity_access.models import Membership, User
from app.modules.identity_access.service import authenticate
from tests.test_auth import REGISTER_PAYLOAD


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


async def _default_pipeline(client: AsyncClient, headers: dict[str, str]) -> dict:
    response = await client.get("/api/v1/pipelines", headers=headers)
    assert response.status_code == 200
    assert response.json()["total"] == 1
    return response.json()["items"][0]


def _stage(pipeline: dict, name: str) -> dict:
    return next(stage for stage in pipeline["stages"] if stage["name"] == name)


async def test_default_pipeline_created_on_register(client: AsyncClient) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    pipeline = await _default_pipeline(client, headers)

    assert pipeline["name"] == "Воронка продаж"
    names = [stage["name"] for stage in pipeline["stages"]]
    assert names == [
        "Новый",
        "В работе",
        "Предложение",
        "Переговоры",
        "Закрыта успешно",
        "Закрыта без сделки",
    ]
    assert _stage(pipeline, "Закрыта успешно")["outcome"] == "won"
    assert _stage(pipeline, "Закрыта без сделки")["outcome"] == "lost"
    assert _stage(pipeline, "Новый")["outcome"] is None


async def test_pipeline_search_is_paginated_and_tenant_scoped(client: AsyncClient) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    for name in ("Сервис север", "Сервис юг"):
        response = await client.post("/api/v1/pipelines", json={"name": name}, headers=headers)
        assert response.status_code == 201

    other = await client.post(
        "/api/v1/auth/register",
        json={**REGISTER_PAYLOAD, "organization_slug": "other-org", "email": "other@example.com"},
    )
    other_token = other.json()["access_token"]
    other_me = await client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {other_token}"}
    )
    other_headers = _headers(other_token, other_me.json()["memberships"][0]["tenant_id"])
    created = await client.post(
        "/api/v1/pipelines", json={"name": "Сервис чужой"}, headers=other_headers
    )
    assert created.status_code == 201

    response = await client.get(
        "/api/v1/pipelines", params={"search": "сЕрВиС", "limit": 1, "offset": 0}, headers=headers
    )
    assert response.status_code == 200
    assert response.json()["total"] == 2
    assert len(response.json()["items"]) == 1
    next_page = await client.get(
        "/api/v1/pipelines", params={"search": "сервис", "limit": 1, "offset": 1}, headers=headers
    )
    assert next_page.status_code == 200
    assert next_page.json()["total"] == 2
    assert next_page.json()["items"][0]["id"] != response.json()["items"][0]["id"]
    no_access = await client.get("/api/v1/pipelines", params={"search": "чужой"}, headers=headers)
    assert no_access.json()["total"] == 0


async def test_pipeline_and_stage_crud_and_audit(client: AsyncClient) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)

    created = await client.post(
        "/api/v1/pipelines",
        json={
            "name": "Продления",
            "stages": [
                {"name": "Заявка"},
                {"name": "Счёт"},
                {"name": "Оплачено", "outcome": "won"},
            ],
        },
        headers=headers,
    )
    assert created.status_code == 201
    pipeline = created.json()
    assert [stage["name"] for stage in pipeline["stages"]] == ["Заявка", "Счёт", "Оплачено"]
    assert pipeline["stages"][0]["position"] == 1
    pipeline_id = pipeline["id"]

    stage = await client.post(
        f"/api/v1/pipelines/{pipeline_id}/stages",
        json={"name": "Дожим", "outcome": "lost"},
        headers=headers,
    )
    assert stage.status_code == 201
    stage_id = stage.json()["id"]
    assert stage.json()["position"] == 4
    assert stage.json()["outcome"] == "lost"

    patched_stage = await client.patch(
        f"/api/v1/pipelines/{pipeline_id}/stages/{stage_id}",
        json={"name": "Отказ", "outcome": None},
        headers=headers,
    )
    assert patched_stage.status_code == 200
    assert patched_stage.json()["name"] == "Отказ"
    assert patched_stage.json()["outcome"] is None

    patched = await client.patch(
        f"/api/v1/pipelines/{pipeline_id}", json={"name": "Вторичные продажи"}, headers=headers
    )
    assert patched.status_code == 200
    assert patched.json()["name"] == "Вторичные продажи"
    assert len(patched.json()["stages"]) == 4

    assert (await client.get(f"/api/v1/pipelines/{stage_id}", headers=headers)).status_code == 404
    deleted_stage = await client.delete(
        f"/api/v1/pipelines/{pipeline_id}/stages/{stage_id}", headers=headers
    )
    assert deleted_stage.status_code == 204
    deleted = await client.delete(f"/api/v1/pipelines/{pipeline_id}", headers=headers)
    assert deleted.status_code == 204
    assert (await client.get("/api/v1/pipelines", headers=headers)).json()["total"] == 1

    async with get_session_factory()() as session:
        actions = list(
            await session.scalars(
                select(AuditLog.action)
                .where(AuditLog.tenant_id == uuid.UUID(tenant_id))
                .order_by(AuditLog.created_at)
            )
        )
    for expected in (
        "pipeline.created",
        "stage.created",
        "stage.updated",
        "pipeline.updated",
        "stage.deleted",
        "pipeline.deleted",
    ):
        assert expected in actions


async def test_deal_crud_and_status_derivation(client: AsyncClient) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    pipeline = await _default_pipeline(client, headers)
    company = await client.post("/api/v1/companies", json={"name": "Ромашка"}, headers=headers)
    contact = await client.post(
        "/api/v1/contacts", json={"full_name": "Иван Петров"}, headers=headers
    )
    lead = await client.post("/api/v1/leads", json={"title": "Заявка с сайта"}, headers=headers)

    created = await client.post(
        "/api/v1/deals",
        json={
            "title": "Поставка оборудования",
            "stage_id": _stage(pipeline, "В работе")["id"],
            "amount": "150000.00",
            "expected_close_date": "2026-12-31",
            "company_id": company.json()["id"],
            "contact_id": contact.json()["id"],
            "lead_id": lead.json()["id"],
            "comment": "Ждёт КП",
        },
        headers=headers,
    )
    assert created.status_code == 201
    deal = created.json()
    assert deal["status"] == "open"
    assert deal["stage_name"] == "В работе"
    assert deal["pipeline_name"] == "Воронка продаж"
    assert Decimal(str(deal["amount"])) == Decimal("150000.00")
    assert deal["expected_close_date"] == "2026-12-31"
    assert deal["company_name"] == "Ромашка"
    assert deal["contact_name"] == "Иван Петров"
    assert deal["lead_title"] == "Заявка с сайта"
    deal_id = deal["id"]

    won = await client.patch(
        f"/api/v1/deals/{deal_id}",
        json={"stage_id": _stage(pipeline, "Закрыта успешно")["id"]},
        headers=headers,
    )
    assert won.status_code == 200
    assert won.json()["status"] == "won"
    assert won.json()["stage_name"] == "Закрыта успешно"
    assert won.json()["title"] == "Поставка оборудования"

    reopened = await client.patch(
        f"/api/v1/deals/{deal_id}",
        json={"stage_id": _stage(pipeline, "Переговоры")["id"]},
        headers=headers,
    )
    assert reopened.json()["status"] == "open"

    lost = await client.patch(
        f"/api/v1/deals/{deal_id}",
        json={"stage_id": _stage(pipeline, "Закрыта без сделки")["id"]},
        headers=headers,
    )
    assert lost.json()["status"] == "lost"

    card = await client.get(f"/api/v1/deals/{deal_id}", headers=headers)
    assert card.json()["status"] == "lost"

    deleted = await client.delete(f"/api/v1/deals/{deal_id}", headers=headers)
    assert deleted.status_code == 204
    assert (await client.get("/api/v1/deals", headers=headers)).json()["total"] == 0

    async with get_session_factory()() as session:
        actions = list(
            await session.scalars(
                select(AuditLog.action)
                .where(AuditLog.tenant_id == uuid.UUID(tenant_id))
                .order_by(AuditLog.created_at)
            )
        )
    assert "deal.created" in actions
    assert "deal.updated" in actions
    assert "deal.deleted" in actions


async def test_stage_and_pipeline_delete_blocked_by_deals(client: AsyncClient) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    pipeline = await _default_pipeline(client, headers)
    stage_id = _stage(pipeline, "Новый")["id"]

    deal = await client.post(
        "/api/v1/deals", json={"title": "Тест", "stage_id": stage_id}, headers=headers
    )
    assert deal.status_code == 201

    blocked_stage = await client.delete(
        f"/api/v1/pipelines/{pipeline['id']}/stages/{stage_id}", headers=headers
    )
    assert blocked_stage.status_code == 409
    assert blocked_stage.json()["error"]["code"] == "stage_has_deals"

    blocked_pipeline = await client.delete(f"/api/v1/pipelines/{pipeline['id']}", headers=headers)
    assert blocked_pipeline.status_code == 409
    assert blocked_pipeline.json()["error"]["code"] == "pipeline_has_deals"

    deleted_deal = await client.delete(f"/api/v1/deals/{deal.json()['id']}", headers=headers)
    assert deleted_deal.status_code == 204
    assert (
        await client.delete(
            f"/api/v1/pipelines/{pipeline['id']}/stages/{stage_id}", headers=headers
        )
    ).status_code == 204


async def test_deal_validation_and_tenant_isolation(client: AsyncClient) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    pipeline = await _default_pipeline(client, headers)

    empty_title = await client.post(
        "/api/v1/deals",
        json={"title": "", "stage_id": pipeline["stages"][0]["id"]},
        headers=headers,
    )
    assert empty_title.status_code == 422

    bad_amount = await client.post(
        "/api/v1/deals",
        json={"title": "Тест", "stage_id": pipeline["stages"][0]["id"], "amount": "-5"},
        headers=headers,
    )
    assert bad_amount.status_code == 422

    unknown_stage = await client.post(
        "/api/v1/deals", json={"title": "Тест", "stage_id": str(uuid.uuid4())}, headers=headers
    )
    assert unknown_stage.status_code == 404
    assert unknown_stage.json()["error"]["code"] == "stage_not_found"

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
    pipeline_b = await _default_pipeline(client, headers_b)

    foreign_stage = await client.post(
        "/api/v1/deals",
        json={"title": "Тест", "stage_id": _stage(pipeline_b, "Новый")["id"]},
        headers=headers,
    )
    assert foreign_stage.status_code == 404
    assert foreign_stage.json()["error"]["code"] == "stage_not_found"

    foreign_pipeline = await client.get(f"/api/v1/pipelines/{pipeline_b['id']}", headers=headers)
    assert foreign_pipeline.status_code == 404
    assert foreign_pipeline.json()["error"]["code"] == "pipeline_not_found"
    assert (
        await client.patch(
            f"/api/v1/pipelines/{pipeline_b['id']}", json={"name": "X"}, headers=headers
        )
    ).status_code == 404
    foreign_delete = await client.delete(f"/api/v1/pipelines/{pipeline_b['id']}", headers=headers)
    assert foreign_delete.status_code == 404

    deal_b = await client.post(
        "/api/v1/deals",
        json={"title": "Чужая сделка", "stage_id": _stage(pipeline_b, "Новый")["id"]},
        headers=headers_b,
    )
    assert deal_b.status_code == 201
    assert (await client.get("/api/v1/deals", headers=headers)).json()["total"] == 0
    assert (
        await client.get(f"/api/v1/deals/{deal_b.json()['id']}", headers=headers)
    ).status_code == 404

    foreign_company = await client.post(
        "/api/v1/companies", json={"name": "Чужая"}, headers=headers_b
    )
    denied = await client.post(
        "/api/v1/deals",
        json={
            "title": "Тест",
            "stage_id": pipeline["stages"][0]["id"],
            "company_id": foreign_company.json()["id"],
        },
        headers=headers,
    )
    assert denied.status_code == 404
    assert denied.json()["error"]["code"] == "company_not_found"


async def test_deal_permissions(client: AsyncClient) -> None:
    _, tenant_id = await _owner(client)
    member_token = await _member_token(tenant_id, "member@example.com", "member")
    headers = _headers(member_token, tenant_id)

    pipelines = await client.get("/api/v1/pipelines", headers=headers)
    assert pipelines.status_code == 200
    pipeline = pipelines.json()["items"][0]

    created = await client.post(
        "/api/v1/deals",
        json={"title": "Сделка участника", "stage_id": pipeline["stages"][0]["id"]},
        headers=headers,
    )
    assert created.status_code == 201
    deal_id = created.json()["id"]

    deleted = await client.delete(f"/api/v1/deals/{deal_id}", headers=headers)
    assert deleted.status_code == 403
    assert deleted.json()["error"]["code"] == "permission_denied"

    deleted_stage = await client.delete(
        f"/api/v1/pipelines/{pipeline['id']}/stages/{_stage(pipeline, 'Переговоры')['id']}",
        headers=headers,
    )
    assert deleted_stage.status_code == 403


async def test_deal_filters_and_sorting(client: AsyncClient) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    default = await _default_pipeline(client, headers)
    custom = await client.post(
        "/api/v1/pipelines",
        json={"name": "Партнёры", "stages": [{"name": "Черновик"}]},
        headers=headers,
    )
    custom_pipeline = custom.json()

    await client.post(
        "/api/v1/deals",
        json={"title": "Первая", "stage_id": _stage(default, "Новый")["id"], "amount": "300"},
        headers=headers,
    )
    won_deal = await client.post(
        "/api/v1/deals",
        json={
            "title": "Вторая",
            "stage_id": _stage(default, "Закрыта успешно")["id"],
            "amount": "100",
        },
        headers=headers,
    )
    await client.post(
        "/api/v1/deals",
        json={
            "title": "Третья",
            "stage_id": custom_pipeline["stages"][0]["id"],
            "amount": "200",
        },
        headers=headers,
    )
    assert won_deal.json()["status"] == "won"

    by_pipeline = await client.get(
        f"/api/v1/deals?pipeline_id={custom_pipeline['id']}", headers=headers
    )
    assert by_pipeline.json()["total"] == 1
    assert by_pipeline.json()["items"][0]["title"] == "Третья"
    assert by_pipeline.json()["items"][0]["pipeline_name"] == "Партнёры"

    by_status = await client.get("/api/v1/deals?status=won", headers=headers)
    assert by_status.json()["total"] == 1
    assert by_status.json()["items"][0]["title"] == "Вторая"

    searched = await client.get("/api/v1/deals?search=рвая", headers=headers)
    assert searched.json()["total"] == 1

    sorted_amount = await client.get("/api/v1/deals?sort_by=amount&order=asc", headers=headers)
    amounts = [Decimal(str(item["amount"])) for item in sorted_amount.json()["items"]]
    assert amounts == [Decimal("100"), Decimal("200"), Decimal("300")]

    bad_sort = await client.get("/api/v1/deals?sort_by=comment", headers=headers)
    assert bad_sort.status_code == 422
    assert bad_sort.json()["error"]["code"] == "invalid_sort"


async def test_deal_transition_history(client: AsyncClient) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    pipeline = await _default_pipeline(client, headers)

    created = await client.post(
        "/api/v1/deals",
        json={"title": "Контракт", "stage_id": _stage(pipeline, "Новый")["id"]},
        headers=headers,
    )
    assert created.status_code == 201
    deal_id = created.json()["id"]

    history = await client.get(f"/api/v1/deals/{deal_id}/history", headers=headers)
    assert history.status_code == 200
    items = history.json()["items"]
    assert history.json()["total"] == 1
    assert items[0]["from_stage_name"] is None
    assert items[0]["to_stage_name"] == "Новый"
    assert items[0]["to_status"] == "open"
    assert items[0]["actor_name"] == REGISTER_PAYLOAD["full_name"]

    moved = await client.patch(
        f"/api/v1/deals/{deal_id}",
        json={"stage_id": _stage(pipeline, "Закрыта успешно")["id"]},
        headers=headers,
    )
    assert moved.status_code == 200

    # Переименование без смены этапа не создаёт переход.
    renamed = await client.patch(
        f"/api/v1/deals/{deal_id}", json={"title": "Контракт-2"}, headers=headers
    )
    assert renamed.status_code == 200
    # Повторный перенос на тот же этап — тоже.
    same_stage = await client.patch(
        f"/api/v1/deals/{deal_id}",
        json={"stage_id": _stage(pipeline, "Закрыта успешно")["id"]},
        headers=headers,
    )
    assert same_stage.status_code == 200

    history = await client.get(f"/api/v1/deals/{deal_id}/history?order=asc", headers=headers)
    items = history.json()["items"]
    assert history.json()["total"] == 2
    assert (items[0]["from_stage_name"], items[0]["to_stage_name"]) == (None, "Новый")
    assert (items[1]["from_stage_name"], items[1]["to_stage_name"]) == ("Новый", "Закрыта успешно")
    assert items[1]["to_status"] == "won"

    # Снимки названий: переименование этапа не переписывает историю.
    await client.patch(
        f"/api/v1/pipelines/{pipeline['id']}/stages/{_stage(pipeline, 'Закрыта успешно')['id']}",
        json={"name": "Успех"},
        headers=headers,
    )
    history = await client.get(f"/api/v1/deals/{deal_id}/history", headers=headers)
    assert history.json()["items"][0]["to_stage_name"] == "Закрыта успешно"

    deleted = await client.delete(f"/api/v1/deals/{deal_id}", headers=headers)
    assert deleted.status_code == 204
    assert (
        await client.get(f"/api/v1/deals/{deal_id}/history", headers=headers)
    ).status_code == 404
    async with get_session_factory()() as session:
        leftovers = await session.scalar(
            select(func.count())
            .select_from(DealTransition)
            .where(DealTransition.deal_id == uuid.UUID(deal_id))
        )
    assert leftovers == 0


async def test_transition_history_isolation(client: AsyncClient) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    pipeline = await _default_pipeline(client, headers)
    created = await client.post(
        "/api/v1/deals",
        json={"title": "Тайна", "stage_id": _stage(pipeline, "Новый")["id"]},
        headers=headers,
    )
    deal_id = created.json()["id"]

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

    denied = await client.get(f"/api/v1/deals/{deal_id}/history", headers=headers_b)
    assert denied.status_code == 404
    assert denied.json()["error"]["code"] == "deal_not_found"

    # Участник видит историю (deal.view), но не правит её через API CRUD-эндпоинтов.
    member = await _member_token(tenant_id, "member-history@example.com", "member")
    member_headers = _headers(member, tenant_id)
    allowed = await client.get(f"/api/v1/deals/{deal_id}/history", headers=member_headers)
    assert allowed.status_code == 200
    assert allowed.json()["total"] == 1


async def _member_ids(client: AsyncClient, headers: dict[str, str]) -> dict[str, str]:
    response = await client.get("/api/v1/organizations/members", headers=headers)
    assert response.status_code == 200
    return {item["full_name"]: item["user_id"] for item in response.json()}


async def test_deal_owner_and_members_directory(client: AsyncClient) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    pipeline = await _default_pipeline(client, headers)

    members = await _member_ids(client, headers)
    owner_id = members["Владелец Организации"]

    created = await client.post(
        "/api/v1/deals",
        json={
            "title": "Контракт",
            "stage_id": _stage(pipeline, "Новый")["id"],
            "owner_id": owner_id,
        },
        headers=headers,
    )
    assert created.status_code == 201
    deal = created.json()
    assert deal["owner_id"] == owner_id
    assert deal["owner_name"] == "Владелец Организации"
    deal_id = deal["id"]

    listed = await client.get("/api/v1/deals", headers=headers)
    assert listed.json()["items"][0]["owner_name"] == "Владелец Организации"

    cleared = await client.patch(
        f"/api/v1/deals/{deal_id}", json={"owner_id": None}, headers=headers
    )
    assert cleared.status_code == 200
    assert cleared.json()["owner_name"] is None

    foreign = await client.patch(
        f"/api/v1/deals/{deal_id}", json={"owner_id": str(uuid.uuid4())}, headers=headers
    )
    assert foreign.status_code == 404
    assert foreign.json()["error"]["code"] == "member_not_found"


async def test_deal_participants(client: AsyncClient) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    pipeline = await _default_pipeline(client, headers)
    created = await client.post(
        "/api/v1/deals",
        json={"title": "Проект", "stage_id": _stage(pipeline, "Новый")["id"]},
        headers=headers,
    )
    deal_id = created.json()["id"]

    await _member_token(tenant_id, "worker@example.com", "member")
    members = await _member_ids(client, headers)
    worker_id = members["Участник"]

    added = await client.post(
        f"/api/v1/deals/{deal_id}/participants",
        json={"user_id": worker_id, "role": "observer"},
        headers=headers,
    )
    assert added.status_code == 201
    participant = added.json()
    assert participant["role"] == "observer"
    assert participant["user_name"] == "Участник"

    listing = await client.get(f"/api/v1/deals/{deal_id}/participants", headers=headers)
    assert listing.status_code == 200
    assert len(listing.json()) == 1

    duplicate = await client.post(
        f"/api/v1/deals/{deal_id}/participants",
        json={"user_id": worker_id, "role": "participant"},
        headers=headers,
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "participant_exists"

    stranger = await client.post(
        f"/api/v1/deals/{deal_id}/participants",
        json={"user_id": str(uuid.uuid4())},
        headers=headers,
    )
    assert stranger.status_code == 404
    assert stranger.json()["error"]["code"] == "member_not_found"

    removed = await client.delete(
        f"/api/v1/deals/{deal_id}/participants/{participant['id']}", headers=headers
    )
    assert removed.status_code == 204
    again = await client.delete(
        f"/api/v1/deals/{deal_id}/participants/{participant['id']}", headers=headers
    )
    assert again.status_code == 404
    assert again.json()["error"]["code"] == "participant_not_found"

    # Удаление сделки каскадно снимает участников.
    await client.post(
        f"/api/v1/deals/{deal_id}/participants", json={"user_id": worker_id}, headers=headers
    )
    assert (await client.delete(f"/api/v1/deals/{deal_id}", headers=headers)).status_code == 204
    async with get_session_factory()() as session:
        leftovers = await session.scalar(select(func.count()).select_from(DealParticipant))
    assert leftovers == 0

    async with get_session_factory()() as session:
        actions = list(
            await session.scalars(
                select(AuditLog.action)
                .where(AuditLog.tenant_id == uuid.UUID(tenant_id))
                .order_by(AuditLog.created_at)
            )
        )
    assert "deal.participant_added" in actions
    assert "deal.participant_removed" in actions


async def test_participants_tenant_isolation(client: AsyncClient) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    pipeline = await _default_pipeline(client, headers)
    created = await client.post(
        "/api/v1/deals",
        json={"title": "Секрет", "stage_id": _stage(pipeline, "Новый")["id"]},
        headers=headers,
    )
    deal_id = created.json()["id"]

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
    members_b = await client.get("/api/v1/organizations/members", headers=headers_b)
    other_user_id = members_b.json()[0]["user_id"]

    assert (
        await client.get(f"/api/v1/deals/{deal_id}/participants", headers=headers_b)
    ).status_code == 404

    # Пользователь организации B не состоит в организации A → member_not_found.
    foreign_owner = await client.post(
        "/api/v1/deals",
        json={
            "title": "Тест",
            "stage_id": _stage(pipeline, "Новый")["id"],
            "owner_id": other_user_id,
        },
        headers=headers,
    )
    assert foreign_owner.status_code == 404
    assert foreign_owner.json()["error"]["code"] == "member_not_found"
