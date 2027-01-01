"""Проверки правил двух операторов в памяти, без подмены резервных копий в базе."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.platform_core.database_registry import deletion_governance as service
from app.platform_core.database_registry.deletion_models import TenantDeletionApproval


@pytest.fixture
def decision(monkeypatch):
    tenant, first, second = uuid4(), uuid4(), uuid4()
    approval = TenantDeletionApproval(
        id=uuid4(),
        tenant_id=tenant,
        requested_by=first,
        status="pending",
        expires_at=datetime.now(UTC) + timedelta(hours=1),
    )
    users = {actor: SimpleNamespace(id=actor, is_active=True) for actor in (first, second)}
    session = SimpleNamespace(
        get=AsyncMock(side_effect=lambda model, identifier: users.get(identifier))
    )
    monkeypatch.setattr(service, "configured_operator_ids", lambda: {first, second})
    monkeypatch.setattr(
        service, "_lock_organization", AsyncMock(return_value=SimpleNamespace(id=tenant))
    )
    monkeypatch.setattr(service, "_approval", AsyncMock(return_value=approval))
    holds = AsyncMock()
    current = AsyncMock()
    audit = AsyncMock()
    monkeypatch.setattr(service, "_no_active_holds", holds)
    monkeypatch.setattr(service, "_check_current", current)
    monkeypatch.setattr(service, "_audit", audit)
    return SimpleNamespace(
        tenant=tenant,
        first=first,
        second=second,
        approval=approval,
        session=session,
        users=users,
        holds=holds,
        current=current,
        audit=audit,
    )


async def decide(fixture, actor, value):
    return await service.decide_approval(
        fixture.session,
        fixture.tenant,
        actor,
        fixture.approval.id,
        value,
        "Проверяемое решение оператора",
    )


@pytest.mark.parametrize("value", ["approve", "reject"])
async def test_requester_cannot_act_as_second_operator(decision, value):
    with pytest.raises(service.DeletionGovernanceError) as error:
        await decide(decision, decision.first, value)
    assert error.value.code == "tdm_dual_control_required"
    assert decision.approval.status == "pending"
    decision.current.assert_not_awaited()
    decision.audit.assert_not_awaited()


async def test_second_operator_is_recorded_after_target_and_hold_checks(decision):
    result = await decide(decision, decision.second, "approve")
    assert result.status == "approved" and result.approved_by == decision.second
    assert result.approved_at is not None
    decision.holds.assert_awaited_once()
    decision.current.assert_awaited_once()
    decision.audit.assert_awaited_once()


async def test_inactive_requester_invalidates_second_operator_approval(decision):
    decision.users[decision.first].is_active = False
    with pytest.raises(service.DeletionGovernanceError) as error:
        await decide(decision, decision.second, "approve")
    assert error.value.status_code == 403
    assert decision.approval.status == "pending"
    decision.audit.assert_not_awaited()


@pytest.mark.parametrize("status", ["approved", "revoked", "executing", "executed"])
async def test_closed_or_executing_request_cannot_be_approved_again(decision, status):
    decision.approval.status = status
    with pytest.raises(service.DeletionGovernanceError):
        await decide(decision, decision.second, "approve")
    decision.current.assert_not_awaited()
    decision.audit.assert_not_awaited()


async def test_expired_request_cannot_be_approved(decision):
    decision.approval.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    with pytest.raises(service.DeletionGovernanceError) as error:
        await decide(decision, decision.second, "approve")
    assert error.value.code == "approval_not_pending"
    decision.audit.assert_not_awaited()


@pytest.mark.parametrize(
    "guard,code", [("holds", "tenant_legal_hold"), ("current", "deletion_target_changed")]
)
async def test_hold_or_changed_target_blocks_approval(decision, guard, code):
    getattr(decision, guard).side_effect = service.DeletionGovernanceError(
        code, "Контрольный отказ"
    )
    with pytest.raises(service.DeletionGovernanceError) as error:
        await decide(decision, decision.second, "approve")
    assert error.value.code == code
    assert decision.approval.status == "pending"
    decision.audit.assert_not_awaited()


async def test_unconfigured_actor_cannot_decide(decision):
    with pytest.raises(service.DeletionGovernanceError) as error:
        await decide(decision, uuid4(), "approve")
    assert error.value.status_code == 403
    decision.audit.assert_not_awaited()
