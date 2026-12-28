from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy import select, update

from app.core.database import get_session_factory
from app.modules.relationships.definitions import DEFINITIONS
from app.modules.relationships.models import ProductRelationship, RelationshipLifecycleEvent
from app.modules.relationships.retention import purge_expired_relationship_data
from tests.test_deals import _headers, _owner
from tests.test_relationships import _deal, _task


async def _create_generic_relationship(
    client: AsyncClient, headers: dict[str, str]
) -> tuple[dict, dict, dict]:
    deal = await _deal(client, headers, "Сделка для retention")
    task = await _task(client, headers, "Задача для retention")
    enabled = await client.put(
        "/api/v1/relationship-policies/tasks.task_related_to_deal",
        json={"is_enabled": True},
        headers=headers,
    )
    assert enabled.status_code == 200
    created = await client.post(
        "/api/v1/relationships",
        json={
            "relation_code": "tasks.task_related_to_deal",
            "source": {
                "product_code": "tasks",
                "entity_type": "task",
                "entity_id": task["id"],
            },
            "target": {
                "product_code": "crm",
                "entity_type": "deal",
                "entity_id": deal["id"],
            },
            "metadata": {},
        },
        headers=headers,
    )
    assert created.status_code == 201
    return deal, task, created.json()


async def test_retention_purge_removes_expired_detached_history_and_row(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    deal, _, created = await _create_generic_relationship(client, headers)

    code = "tasks.task_related_to_deal"
    monkeypatch.setitem(
        DEFINITIONS,
        code,
        replace(DEFINITIONS[code], target_delete_policy="detach"),
    )
    deleted = await client.delete(f"/api/v1/deals/{deal['id']}", headers=headers)
    assert deleted.status_code == 204

    expired_at = datetime.now(UTC) - timedelta(days=40)
    async with get_session_factory()() as session:
        await session.execute(
            update(RelationshipLifecycleEvent)
            .where(RelationshipLifecycleEvent.tenant_id == UUID(tenant_id))
            .values(occurred_at=expired_at)
        )
        await session.execute(
            update(ProductRelationship)
            .where(ProductRelationship.id == UUID(created["id"]))
            .values(deleted_at=expired_at)
        )
        result = await purge_expired_relationship_data(
            session,
            retention_days=30,
            batch_size=100,
            now=datetime.now(UTC),
        )
        await session.commit()

    assert result.events_deleted == 1
    assert result.relationships_deleted == 1
    async with get_session_factory()() as session:
        assert await session.get(ProductRelationship, UUID(created["id"])) is None
        event = await session.scalar(
            select(RelationshipLifecycleEvent).where(
                RelationshipLifecycleEvent.tenant_id == UUID(tenant_id)
            )
        )
        assert event is None


async def test_retention_keeps_live_preserve_tombstone_and_its_history(
    client: AsyncClient,
) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    deal, _, created = await _create_generic_relationship(client, headers)
    deleted = await client.delete(f"/api/v1/deals/{deal['id']}", headers=headers)
    assert deleted.status_code == 204

    expired_at = datetime.now(UTC) - timedelta(days=40)
    async with get_session_factory()() as session:
        row = await session.get(ProductRelationship, UUID(created["id"]))
        assert row is not None
        assert row.deleted_at is None
        assert row.target_deleted_at is not None
        await session.execute(
            update(RelationshipLifecycleEvent)
            .where(RelationshipLifecycleEvent.tenant_id == UUID(tenant_id))
            .values(occurred_at=expired_at)
        )
        result = await purge_expired_relationship_data(
            session,
            retention_days=30,
            batch_size=100,
            now=datetime.now(UTC),
        )
        await session.commit()

    assert result.events_deleted == 0
    assert result.relationships_deleted == 0
    async with get_session_factory()() as session:
        assert await session.get(ProductRelationship, UUID(created["id"])) is not None
        event = await session.scalar(
            select(RelationshipLifecycleEvent).where(
                RelationshipLifecycleEvent.tenant_id == UUID(tenant_id)
            )
        )
        assert event is not None


async def test_retention_purge_rejects_invalid_batch_and_naive_time(
    client: AsyncClient,
) -> None:
    async with get_session_factory()() as session:
        with pytest.raises(ValueError, match="batch_size"):
            await purge_expired_relationship_data(session, retention_days=30, batch_size=0)
        with pytest.raises(ValueError, match="timezone-aware"):
            await purge_expired_relationship_data(
                session, retention_days=30, now=datetime(2020, 1, 1)
            )
