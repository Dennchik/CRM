"""Операторские решения сохраняются в Core; каждая учётная запись действует от себя."""

from typing import Annotated
from uuid import NAMESPACE_URL, UUID, uuid5

from fastapi import APIRouter, Depends, Header, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import get_core_db_session
from app.api.v1.endpoints.tdm_admin import _validate_idempotency_key, require_platform_operator
from app.platform_core.database_registry import deletion_governance as service
from app.platform_core.database_registry.deletion_models import (
    TenantDeletionApproval,
    TenantLegalHold,
)
from app.platform_core.database_registry.deletion_schemas import (
    DecisionReason,
    DeletionApprovalCreate,
    DeletionApprovalDecision,
    DeletionApprovalResponse,
    LegalHoldCreate,
    LegalHoldResponse,
)
from app.platform_core.identity.models import User

router = APIRouter(prefix="/platform/tdm/tenants/{tenant_id}", tags=["Platform TDM"])
Operator = Annotated[User, Depends(require_platform_operator)]
CoreSession = Annotated[AsyncSession, Depends(get_core_db_session)]


@router.get("/legal-holds", response_model=list[LegalHoldResponse])
async def list_legal_holds(
    tenant_id: UUID,
    _actor: Operator,
    session: CoreSession,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[TenantLegalHold]:
    return list(
        await session.scalars(
            select(TenantLegalHold)
            .where(
                TenantLegalHold.tenant_id == tenant_id,
            )
            .order_by(
                TenantLegalHold.released_at.is_not(None),
                TenantLegalHold.created_at.desc(),
                TenantLegalHold.id,
            )
            .limit(limit)
        .offset(offset)
        )
    )


@router.post("/legal-holds", response_model=LegalHoldResponse, status_code=status.HTTP_201_CREATED)
async def create_legal_hold(
    tenant_id: UUID,
    body: LegalHoldCreate,
    actor: Operator,
    session: CoreSession,
    key: Annotated[str, Header(alias="Idempotency-Key")],
) -> TenantLegalHold:
    scoped = _validate_idempotency_key(key, tenant_id=tenant_id, actor_id=actor.id)
    async with session.begin():
        return await service.create_hold(
            session,
            tenant_id,
            actor.id,
            identifier=uuid5(NAMESPACE_URL, "hold:" + scoped),
            reference=body.reference,
            reason=body.reason,
        )


@router.post("/legal-holds/{hold_id}/release", response_model=LegalHoldResponse)
async def release_legal_hold(
    tenant_id: UUID,
    hold_id: UUID,
    body: DecisionReason,
    actor: Operator,
    session: CoreSession,
) -> TenantLegalHold:
    async with session.begin():
        return await service.release_hold(session, tenant_id, actor.id, hold_id, body.reason)


@router.get("/deletion-approvals", response_model=list[DeletionApprovalResponse])
async def list_deletion_approvals(
    tenant_id: UUID,
    _actor: Operator,
    session: CoreSession,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[TenantDeletionApproval]:
    return list(
        await session.scalars(
            select(TenantDeletionApproval)
            .where(
                TenantDeletionApproval.tenant_id == tenant_id,
            )
            .order_by(TenantDeletionApproval.created_at.desc(), TenantDeletionApproval.id)
            .limit(limit)
        .offset(offset)
        )
    )


@router.post(
    "/deletion-approvals",
    response_model=DeletionApprovalResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_deletion_approval(
    tenant_id: UUID,
    body: DeletionApprovalCreate,
    actor: Operator,
    session: CoreSession,
    key: Annotated[str, Header(alias="Idempotency-Key")],
) -> TenantDeletionApproval:
    scoped = _validate_idempotency_key(key, tenant_id=tenant_id, actor_id=actor.id)
    async with session.begin():
        return await service.request_approval(
            session,
            tenant_id,
            actor.id,
            identifier=uuid5(NAMESPACE_URL, "approval:" + scoped),
            **body.model_dump(),
        )


@router.post("/deletion-approvals/{approval_id}/decision", response_model=DeletionApprovalResponse)
async def decide_deletion_approval(
    tenant_id: UUID,
    approval_id: UUID,
    body: DeletionApprovalDecision,
    actor: Operator,
    session: CoreSession,
) -> TenantDeletionApproval:
    async with session.begin():
        return await service.decide_approval(
            session,
            tenant_id,
            actor.id,
            approval_id,
            body.decision,
            body.reason,
        )
