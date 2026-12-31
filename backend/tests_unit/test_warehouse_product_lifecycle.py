"""Переходы складского продукта без подключения к базам данных."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.core.tenant import TenantContext
from app.modules.product_registry import service
from app.modules.product_registry.models import TenantProductEntitlement, TenantProductInstallation
from app.platform_core.product_registry.manifests import (
    CRM_MANIFEST,
    TASKS_MANIFEST,
    WAREHOUSE_MANIFEST,
)
from app.platform_core.product_registry.registry import manifest_digest


def installation(code="warehouse", state="active"):
    manifest = {"warehouse": WAREHOUSE_MANIFEST, "crm": CRM_MANIFEST, "tasks": TASKS_MANIFEST}[code]
    return TenantProductInstallation(
        tenant_id=uuid4(),
        product_code=code,
        status=state,
        manifest_version=manifest.version,
        manifest_digest=manifest_digest(manifest),
    )


@pytest.fixture
def environment(monkeypatch):
    manifests = [CRM_MANIFEST, TASKS_MANIFEST, WAREHOUSE_MANIFEST]
    monkeypatch.setattr(
        service,
        "get_product_manifest",
        lambda code: next((item for item in manifests if item.product_code == code), None),
    )
    monkeypatch.setattr(service, "product_installation_order", lambda: manifests)
    monkeypatch.setattr(service, "list_product_manifests", lambda: manifests)
    rows = {"warehouse": installation()}
    entitlement = TenantProductEntitlement(status="granted", valid_from=None, valid_until=None)
    session = SimpleNamespace(
        scalar=AsyncMock(return_value=entitlement),
        scalars=AsyncMock(return_value=list(rows.values())),
        commit=AsyncMock(),
        flush=AsyncMock(),
        add=Mock(),
    )
    monkeypatch.setattr(service, "_lock_tenant_installations", AsyncMock(return_value=rows))
    monkeypatch.setattr(service, "_require_entitlement", AsyncMock())
    monkeypatch.setattr(service, "_dependency_blockers", AsyncMock(return_value=[]))
    monkeypatch.setattr(
        service, "_organization_product_response", AsyncMock(return_value="response")
    )
    monkeypatch.setattr(service.audit_service, "record", AsyncMock())
    monkeypatch.setattr(service, "publish_event", AsyncMock())
    return session, rows, entitlement, TenantContext(uuid4(), uuid4(), "owner")


@pytest.mark.parametrize("state", ["installed", "disabled"])
async def test_explicit_activation_returns_product_to_active(environment, state):
    session, rows, _, context = environment
    rows["warehouse"].status = state
    await service.activate_product(session, context.tenant_id, context.user_id, "warehouse")
    assert rows["warehouse"].status == "active"
    session.commit.assert_awaited_once()


@pytest.mark.parametrize("state", ["suspended", "installing", "disabling"])
async def test_organization_cannot_activate_forbidden_state(environment, state):
    session, rows, _, context = environment
    rows["warehouse"].status = state
    with pytest.raises(HTTPException) as error:
        await service.activate_product(session, context.tenant_id, context.user_id, "warehouse")
    assert error.value.status_code == 409
    assert rows["warehouse"].status == state
    session.commit.assert_not_awaited()


async def test_resume_requires_separate_activation(environment):
    session, rows, _, context = environment
    rows["warehouse"].status = "suspended"
    await service.resume_suspended_product(session, context.tenant_id, "warehouse")
    assert rows["warehouse"].status == "installed"
    assert rows["warehouse"].activated_at is None
    session.commit.assert_awaited_once()


@pytest.mark.parametrize("state", ["active", "installed", "disabled", "installing", "disabling"])
async def test_resume_only_accepts_suspended_product(environment, state):
    session, rows, _, context = environment
    rows["warehouse"].status = state
    with pytest.raises(HTTPException) as error:
        await service.resume_suspended_product(session, context.tenant_id, "warehouse")
    assert error.value.status_code == 409
    assert rows["warehouse"].status == state
    session.commit.assert_not_awaited()


async def test_regrant_does_not_resume_or_activate_product(environment):
    session, rows, entitlement, context = environment
    rows["warehouse"].status = "suspended"
    entitlement.status = "revoked"
    await service.set_product_entitlement(
        session, context.tenant_id, "warehouse", granted=True, actor_id=context.user_id
    )
    assert entitlement.status == "granted"
    assert rows["warehouse"].status == "suspended"
    assert entitlement.revoked_at is None


async def test_revocation_suspends_only_warehouse(environment):
    session, rows, entitlement, context = environment
    rows.update(crm=installation("crm"), tasks=installation("tasks"))
    await service.set_product_entitlement(
        session, context.tenant_id, "warehouse", granted=False, actor_id=context.user_id
    )
    assert entitlement.status == "revoked"
    assert rows["warehouse"].status == "suspended"
    assert rows["crm"].status == rows["tasks"].status == "active"


@pytest.mark.parametrize("state", ["expired", "not_yet_valid", "revoked"])
async def test_restored_entitlement_requires_explicit_activation(environment, state):
    session, rows, entitlement, context = environment
    now = datetime.now(UTC)
    if state == "expired":
        entitlement.valid_until = now - timedelta(seconds=1)
    elif state == "not_yet_valid":
        entitlement.valid_from = now + timedelta(days=1)
    else:
        entitlement.status = "revoked"
    await service.set_product_entitlement(
        session, context.tenant_id, "warehouse", granted=True, actor_id=context.user_id
    )
    assert rows["warehouse"].status == "suspended"
    assert entitlement.valid_from is entitlement.valid_until is None


async def test_renewal_of_valid_entitlement_preserves_active_installation(environment):
    session, rows, _, context = environment
    await service.set_product_entitlement(
        session,
        context.tenant_id,
        "warehouse",
        granted=True,
        valid_until=datetime.now(UTC) + timedelta(days=30),
        actor_id=context.user_id,
    )
    assert rows["warehouse"].status == "active"


async def test_restored_dependency_also_requires_explicit_resume_of_dependants(environment):
    session, rows, entitlement, context = environment
    rows.update(crm=installation("crm"), tasks=installation("tasks"))
    entitlement.valid_until = datetime.now(UTC) - timedelta(seconds=1)
    await service.set_product_entitlement(
        session, context.tenant_id, "crm", granted=True, actor_id=context.user_id
    )
    assert rows["crm"].status == rows["tasks"].status == "suspended"
    assert rows["warehouse"].status == "active"


async def test_dependency_suspension_does_not_invent_warehouse_dependency(environment):
    session, rows, _, context = environment
    rows.update(crm=installation("crm"), tasks=installation("tasks"))
    affected = await service.suspend_product(session, context.tenant_id, "crm")
    assert set(affected) == {"crm", "tasks"}
    assert rows["warehouse"].status == "active"


@pytest.mark.parametrize("state", ["installing", "installed", "disabled", "suspended", "disabling"])
async def test_availability_denies_every_inactive_installation(environment, state):
    session, rows, _, context = environment
    rows["warehouse"].status = state
    result = await service.get_product_access(session, context, "warehouse")
    assert not result.available
    assert result.permissions == []


@pytest.mark.parametrize("state", ["revoked", "expired", "not_yet_valid"])
async def test_active_installation_alone_does_not_grant_access(environment, state):
    session, _, entitlement, context = environment
    now = datetime.now(UTC)
    if state == "revoked":
        entitlement.status = "revoked"
    elif state == "expired":
        entitlement.valid_until = now - timedelta(seconds=1)
    else:
        entitlement.valid_from = now + timedelta(days=1)
    result = await service.get_product_access(session, context, "warehouse")
    assert not result.available
    assert result.permissions == []


async def test_manifest_mismatch_denies_access(environment):
    session, rows, _, context = environment
    rows["warehouse"].manifest_digest = "outdated"
    result = await service.get_product_access(session, context, "warehouse")
    assert not result.available


async def test_missing_installation_denies_access(environment):
    session, _, _, context = environment
    session.scalars.return_value = []
    result = await service.get_product_access(session, context, "warehouse")
    assert not result.available


async def test_missing_entitlement_denies_access(environment):
    session, _, _, context = environment
    session.scalar.return_value = None
    result = await service.get_product_access(session, context, "warehouse")
    assert not result.available
