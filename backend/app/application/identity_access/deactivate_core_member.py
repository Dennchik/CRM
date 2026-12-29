"""Деактивация Core Membership и событие фиксируются одной транзакцией."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenant import TenantContext
from app.modules.identity_access.errors import MemberNotFoundError
from app.platform_core.audit.service import identity_audit_recorder
from app.platform_core.database_registry.models import TenantDatabaseOperation
from app.platform_core.database_registry.service import get_ready_tenant_placement
from app.platform_core.events.models import CoreOutboxEvent
from app.platform_core.events.schemas import MembershipDeactivated
from app.platform_core.events.service import publish_core_event, retry_core_event
from app.platform_core.identity.models import Membership, User


async def deactivate_core_member(
    session: AsyncSession, context: TenantContext, user_id: UUID
) -> None:
    membership = await session.scalar(
        select(Membership)
        .where(Membership.tenant_id == context.tenant_id, Membership.user_id == user_id)
        .with_for_update()
    )
    if membership is None or membership.role_code == "owner" or user_id == context.user_id:
        raise MemberNotFoundError()
    user = await session.get(User, user_id)
    if user is None:
        raise MemberNotFoundError()
    if membership.is_active:
        placement, _cluster = await get_ready_tenant_placement(session, context.tenant_id)
        membership.is_active = False
        await publish_core_event(
            session,
            MembershipDeactivated(
                tenant_id=context.tenant_id,
                placement_id=placement.id,
                member_user_id=user_id,
                actor_id=context.user_id,
            ),
            producer="platform.identity",
        )
        await identity_audit_recorder.record(
            session,
            "membership.deactivated",
            actor_id=context.user_id,
            tenant_id=context.tenant_id,
            details={"member_user_id": str(user_id)},
        )
    else:
        # Повтор HTTP-запроса не создаёт новый факт. Повторяем только неуспешную стадию.
        event = await session.scalar(
            select(CoreOutboxEvent)
            .where(
                CoreOutboxEvent.tenant_id == context.tenant_id,
                CoreOutboxEvent.event_type == MembershipDeactivated.event_type,
                CoreOutboxEvent.payload["member_user_id"].astext == str(user_id),
            )
            .order_by(CoreOutboxEvent.created_at.desc(), CoreOutboxEvent.id)
            .limit(1)
            .with_for_update()
        )
        if event is not None and event.status in {"retry", "dead"}:
            await retry_core_event(session, event.id)
            await identity_audit_recorder.record(
                session,
                "membership.core_event_retried",
                actor_id=context.user_id,
                tenant_id=context.tenant_id,
                details={"event_id": str(event.id)},
            )
        key = (
            f"membership-deactivation:{context.tenant_id}:{user_id}:{event.id}"
            if event
            else f"membership-deactivation:{context.tenant_id}:{user_id}"
        )
        operation = await session.scalar(
            select(TenantDatabaseOperation)
            .where(TenantDatabaseOperation.idempotency_key == key)
            .with_for_update()
        )
        if operation is not None and operation.status in {"failed", "cancelled"}:
            operation.status = "queued"
            operation.attempt_count = 0
            operation.available_at = datetime.now(UTC)
            operation.started_at = operation.completed_at = None
            operation.lease_owner = operation.lease_expires_at = None
            operation.error_code = operation.error_message = None
            await identity_audit_recorder.record(
                session,
                "membership.deactivation_retried",
                actor_id=context.user_id,
                tenant_id=context.tenant_id,
                details={"operation_id": str(operation.id)},
            )
    await session.commit()
