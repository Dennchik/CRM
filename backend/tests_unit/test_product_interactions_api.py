from datetime import UTC, datetime
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.api.v1.deps import get_core_verified_tenant_context, get_tenant_db_session
from app.api.v1.endpoints import product_interactions as api
from app.core.tenant import TenantContext
from app.modules.events.monitoring import DeliveryStatus
from app.modules.product_registry.interactions import InteractionInfo

PATH = "/organizations/current/automations/task-completion-activity"


def application(role=None):
    app = FastAPI()
    app.include_router(api.router)
    context = TenantContext(uuid4(), uuid4(), role or "member")
    if role:
        app.dependency_overrides[get_core_verified_tenant_context] = lambda: context
    app.dependency_overrides[get_tenant_db_session] = lambda: None
    return app, context


@pytest.mark.parametrize(
    "role,status", [(None, 401), ("member", 403), ("admin", 200), ("owner", 200)]
)
async def test_configuration_read_permissions(monkeypatch, role, status):
    app, context = application(role)
    get = AsyncMock(return_value=InteractionInfo(available=True))
    monkeypatch.setattr(api.interactions, "get_info", get)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get(PATH)
    assert response.status_code == status
    if status == 200:
        get.assert_awaited_once_with(None, context.tenant_id)
    else:
        get.assert_not_awaited()


async def test_status_is_scoped_to_verified_tenant(monkeypatch):
    app, context = application("owner")
    get = AsyncMock(return_value=DeliveryStatus())
    monkeypatch.setattr(api.monitoring, "consumer_status", get)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get(PATH + "/status")
    assert response.status_code == 200
    assert get.await_args.args[1] == context.tenant_id


async def test_foreign_delivery_cannot_be_replayed(monkeypatch):
    app, _ = application("owner")
    monkeypatch.setattr(
        api.interactions, "get_info", AsyncMock(return_value=InteractionInfo(available=True))
    )
    response_replay = AsyncMock()
    monkeypatch.setattr(api, "replay_dead_delivery", response_replay)
    monkeypatch.setattr(api.monitoring, "scoped_delivery", AsyncMock(return_value=None))
    # Полностью включённая настройка позволяет проверить именно изоляцию строки.
    state = InteractionInfo(
        available=True, enabled=True, version=uuid4(), enabled_at=datetime.now(UTC)
    )
    monkeypatch.setattr(api.interactions, "get_info", AsyncMock(return_value=state))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(
            PATH + f"/deliveries/{uuid4()}/replay", json={"reason": "Проверка"}
        )
    assert response.status_code == 404
    response_replay.assert_not_awaited()


@pytest.mark.parametrize(
    "query", ["sort_field=unknown", "limit=101", "offset=-1", "status=unknown"]
)
async def test_journal_rejects_invalid_query(query):
    app, _ = application("owner")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get(PATH + "/deliveries?" + query)
    assert response.status_code == 422
