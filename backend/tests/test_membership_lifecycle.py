import uuid

from httpx import AsyncClient
from sqlalchemy import select

from app.core.database import get_session_factory
from app.modules.deals.models import Deal, DealParticipant
from app.modules.identity_access.models import Membership, User
from app.modules.tasks.models import Task, TaskParticipant
from tests.test_deals import _headers, _member_token, _owner


async def test_deactivation_preserves_and_processes_all_assignment_types(
    client: AsyncClient,
) -> None:
    owner_token, tenant_id = await _owner(client)
    headers = _headers(owner_token, tenant_id)
    await _member_token(tenant_id, "former-member@example.com", "member")
    await _member_token(tenant_id, "replacement@example.com", "member")

    async with get_session_factory()() as session:
        former_id = str(
            await session.scalar(select(User.id).where(User.email == "former-member@example.com"))
        )
        replacement_id = str(
            await session.scalar(select(User.id).where(User.email == "replacement@example.com"))
        )

    pipelines = await client.get("/api/v1/pipelines", headers=headers)
    stage_id = pipelines.json()["items"][0]["stages"][0]["id"]
    deal = await client.post(
        "/api/v1/deals",
        json={"title": "Сделка бывшего сотрудника", "stage_id": stage_id, "owner_id": former_id},
        headers=headers,
    )
    assert deal.status_code == 201
    deal_participant = await client.post(
        f"/api/v1/deals/{deal.json()['id']}/participants",
        json={"user_id": former_id, "role": "participant"},
        headers=headers,
    )
    assert deal_participant.status_code == 201

    task = await client.post(
        "/api/v1/tasks",
        json={
            "title": "Задача бывшего сотрудника",
            "owner_id": former_id,
            "helper_ids": [former_id],
            "observer_ids": [former_id],
        },
        headers=headers,
    )
    assert task.status_code == 201

    deactivated = await client.post(
        f"/api/v1/organizations/members/{former_id}/deactivate", headers=headers
    )
    assert deactivated.status_code == 204

    notices = await client.get(
        "/api/v1/organizations/membership-deactivation-notices", headers=headers
    )
    assert notices.status_code == 200
    assert len(notices.json()) == 1
    notice = notices.json()[0]
    assert notice["status"] == "open"
    assert notice["member_name"] == "Участник"
    assert len(notice["assignments"]) == 5

    # Повторная деактивация не создаёт второе уведомление.
    repeated = await client.post(
        f"/api/v1/organizations/members/{former_id}/deactivate", headers=headers
    )
    assert repeated.status_code == 204
    assert (
        await client.get("/api/v1/organizations/membership-deactivation-notices", headers=headers)
    ).json().__len__() == 1

    # Частичная обработка не закрывает общее уведомление.
    first_assignment = notice["assignments"][0]
    processed = await client.post(
        f"/api/v1/organizations/membership-deactivation-notices/{notice['id']}"
        f"/assignments/{first_assignment['id']}/process",
        json={"new_assignee_id": replacement_id},
        headers=headers,
    )
    assert processed.status_code == 200
    assert processed.json()["status"] == "open"

    # Все оставшиеся роли переназначаются вручную; только после последней уведомление закрывается.
    current = processed.json()
    remaining = [item for item in current["assignments"] if not item["is_processed"]]
    for assignment in remaining:
        response = await client.post(
            f"/api/v1/organizations/membership-deactivation-notices/{notice['id']}"
            f"/assignments/{assignment['id']}/process",
            json={"new_assignee_id": replacement_id},
            headers=headers,
        )
        assert response.status_code == 200

    final_notice = response.json()
    assert final_notice["status"] == "resolved"
    assert all(item["is_processed"] for item in final_notice["assignments"])

    async with get_session_factory()() as session:
        membership = await session.scalar(
            select(Membership).where(
                Membership.tenant_id == uuid.UUID(tenant_id),
                Membership.user_id == uuid.UUID(former_id),
            )
        )
        deal_row = await session.get(Deal, uuid.UUID(deal.json()["id"]))
        task_row = await session.get(Task, uuid.UUID(task.json()["id"]))
        deal_participants = list(
            await session.scalars(
                select(DealParticipant).where(
                    DealParticipant.tenant_id == uuid.UUID(tenant_id),
                    DealParticipant.deal_id == uuid.UUID(deal.json()["id"]),
                )
            )
        )
        task_participants = list(
            await session.scalars(
                select(TaskParticipant).where(
                    TaskParticipant.tenant_id == uuid.UUID(tenant_id),
                    TaskParticipant.task_id == uuid.UUID(task.json()["id"]),
                )
            )
        )
        assert membership is not None and not membership.is_active
        assert deal_row is not None and deal_row.owner_id == uuid.UUID(replacement_id)
        assert task_row is not None and task_row.owner_id == uuid.UUID(replacement_id)
        assert len(deal_participants) == 1
        assert deal_participants[0].user_id == uuid.UUID(replacement_id)
        assert len(task_participants) == 2
        assert all(item.user_id == uuid.UUID(replacement_id) for item in task_participants)


async def test_deactivation_notice_is_shared_with_admins_not_regular_members(
    client: AsyncClient,
) -> None:
    owner_token, tenant_id = await _owner(client)
    headers = _headers(owner_token, tenant_id)
    admin_token = await _member_token(tenant_id, "notice-admin@example.com", "admin")
    member_token = await _member_token(tenant_id, "notice-member@example.com", "member")

    async with get_session_factory()() as session:
        former_id = str(
            await session.scalar(select(User.id).where(User.email == "notice-member@example.com"))
        )

    pipelines = await client.get("/api/v1/pipelines", headers=headers)
    stage_id = pipelines.json()["items"][0]["stages"][0]["id"]
    deal = await client.post(
        "/api/v1/deals",
        json={"title": "Сделка для уведомления", "stage_id": stage_id, "owner_id": former_id},
        headers=headers,
    )
    assert deal.status_code == 201
    assert (
        await client.post(f"/api/v1/organizations/members/{former_id}/deactivate", headers=headers)
    ).status_code == 204

    admin_headers = _headers(admin_token, tenant_id)
    admin_notices = await client.get(
        "/api/v1/organizations/membership-deactivation-notices", headers=admin_headers
    )
    assert admin_notices.status_code == 200
    assert len(admin_notices.json()) == 1

    member_headers = _headers(member_token, tenant_id)
    forbidden = await client.get(
        "/api/v1/organizations/membership-deactivation-notices", headers=member_headers
    )
    assert forbidden.status_code == 403
