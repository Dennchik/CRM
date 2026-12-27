import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.database import get_session_factory
from app.modules.companies.models import Company
from app.modules.deals.models import Deal, DealParticipant
from app.modules.identity_access.models import Membership
from app.modules.leads.models import Lead
from app.modules.tasks.models import Task, TaskParticipant
from tests.test_auth import REGISTER_PAYLOAD
from tests.test_deals import _headers, _member_token, _owner


async def _register_ids(client: AsyncClient) -> tuple[uuid.UUID, uuid.UUID]:
    suffix = uuid.uuid4().hex[:10]
    payload = {
        **REGISTER_PAYLOAD,
        "email": f"constraints-{suffix}@example.com",
        "organization_slug": f"constraints-{suffix}",
    }
    response = await client.post("/api/v1/auth/register", json=payload)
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


async def test_tenant_aware_fk_rejects_cross_tenant_parent(client: AsyncClient) -> None:
    _, tenant_a = await _register_ids(client)
    _, tenant_b = await _register_ids(client)

    async with get_session_factory()() as session:
        company = Company(tenant_id=tenant_a, name="Компания A")
        session.add(company)
        await session.flush()
        session.add(Lead(tenant_id=tenant_b, title="Лид B", company_id=company.id))
        with pytest.raises(IntegrityError):
            await session.flush()
        await session.rollback()


async def test_inactive_membership_keeps_assignments_and_blocks_delete(
    client: AsyncClient,
) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    await _member_token(tenant_id, "membership-history@example.com", "member")
    members = await client.get("/api/v1/organizations/members", headers=headers)
    member_id = next(item["user_id"] for item in members.json() if item["role_code"] == "member")

    pipelines = await client.get("/api/v1/pipelines", headers=headers)
    stage_id = pipelines.json()["items"][0]["stages"][0]["id"]
    deal = await client.post(
        "/api/v1/deals",
        json={"title": "Сделка с назначением", "stage_id": stage_id, "owner_id": member_id},
        headers=headers,
    )
    assert deal.status_code == 201
    participant = await client.post(
        f"/api/v1/deals/{deal.json()['id']}/participants",
        json={"user_id": member_id, "role": "participant"},
        headers=headers,
    )
    assert participant.status_code == 201

    task = await client.post(
        "/api/v1/tasks",
        json={"title": "Задача с назначением", "owner_id": member_id, "helper_ids": [member_id]},
        headers=headers,
    )
    assert task.status_code == 201

    async with get_session_factory()() as session:
        membership = await session.scalar(
            select(Membership).where(
                Membership.tenant_id == uuid.UUID(tenant_id),
                Membership.user_id == uuid.UUID(member_id),
            )
        )
        assert membership is not None
        membership.is_active = False
        await session.commit()

    # Все четыре ссылки остаются: Deal.owner, DealParticipant, Task.owner, TaskParticipant.
    async with get_session_factory()() as session:
        deal_row = await session.get(Deal, uuid.UUID(deal.json()["id"]))
        task_row = await session.get(Task, uuid.UUID(task.json()["id"]))
        membership = await session.scalar(
            select(Membership).where(
                Membership.tenant_id == uuid.UUID(tenant_id),
                Membership.user_id == uuid.UUID(member_id),
            )
        )
        deal_participant = await session.scalar(
            select(DealParticipant).where(DealParticipant.deal_id == uuid.UUID(deal.json()["id"]))
        )
        task_participant = await session.scalar(
            select(TaskParticipant).where(TaskParticipant.task_id == uuid.UUID(task.json()["id"]))
        )
        assert deal_row is not None and deal_row.owner_id == uuid.UUID(member_id)
        assert task_row is not None and task_row.owner_id == uuid.UUID(member_id)
        assert deal_participant is not None and deal_participant.user_id == uuid.UUID(member_id)
        assert task_participant is not None and task_participant.user_id == uuid.UUID(member_id)
        assert membership is not None and membership.is_active is False

        await session.delete(membership)
        with pytest.raises(IntegrityError):
            await session.flush()
        await session.rollback()

    # Application layer не позволяет создавать новые назначения неактивному участнику.
    rejected_deal_owner = await client.patch(
        f"/api/v1/deals/{deal.json()['id']}", json={"owner_id": member_id}, headers=headers
    )
    assert rejected_deal_owner.status_code == 404
    rejected_deal_participant = await client.post(
        f"/api/v1/deals/{deal.json()['id']}/participants",
        json={"user_id": member_id, "role": "observer"},
        headers=headers,
    )
    assert rejected_deal_participant.status_code == 404
    rejected_task_owner = await client.patch(
        f"/api/v1/tasks/{task.json()['id']}",
        json={"owner_id": member_id},
        headers=headers,
    )
    assert rejected_task_owner.status_code == 404
    rejected_task_assignment = await client.patch(
        f"/api/v1/tasks/{task.json()['id']}",
        json={"helper_ids": [member_id]},
        headers=headers,
    )
    assert rejected_task_assignment.status_code == 404


async def test_nullable_composite_fk_nulls_only_target_column(client: AsyncClient) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    pipelines = await client.get("/api/v1/pipelines", headers=headers)
    stage_id = pipelines.json()["items"][0]["stages"][0]["id"]

    company = await client.post(
        "/api/v1/companies", json={"name": "Удаляемая компания"}, headers=headers
    )
    company_id = company.json()["id"]
    lead = await client.post(
        "/api/v1/leads",
        json={"title": "Лид с компанией", "company_id": company_id},
        headers=headers,
    )
    deal = await client.post(
        "/api/v1/deals",
        json={
            "title": "Сделка с компанией",
            "stage_id": stage_id,
            "company_id": company_id,
        },
        headers=headers,
    )
    task = await client.post(
        "/api/v1/tasks",
        json={"title": "Задача с компанией", "company_id": company_id},
        headers=headers,
    )
    assert lead.status_code == deal.status_code == task.status_code == 201

    deleted = await client.delete(f"/api/v1/companies/{company_id}", headers=headers)
    assert deleted.status_code == 204

    async with get_session_factory()() as session:
        lead_row = await session.get(Lead, uuid.UUID(lead.json()["id"]))
        deal_row = await session.get(Deal, uuid.UUID(deal.json()["id"]))
        task_row = await session.get(Task, uuid.UUID(task.json()["id"]))
        assert lead_row is not None and lead_row.company_id is None
        assert deal_row is not None and deal_row.company_id is None
        assert task_row is not None and task_row.company_id is None
        assert lead_row.tenant_id == deal_row.tenant_id == task_row.tenant_id
        assert str(lead_row.tenant_id) == tenant_id
