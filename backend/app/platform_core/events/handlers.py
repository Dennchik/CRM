"""Реальные Core-подписчики: передача регистрации и деактивации в durable TDM."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.platform_core.database_registry.models import TenantDatabasePlacement
from app.platform_core.database_registry.operations import enqueue_operation
from app.platform_core.events.models import CoreOutboxEvent
from app.platform_core.events.schemas import MembershipDeactivated, ProvisionRequested
from app.platform_core.events.service import CoreEventConflict, CoreSubscription
from app.platform_core.identity.models import Membership, Organization, User


async def _provision_requested(session: AsyncSession, event: CoreOutboxEvent) -> None:
    payload = ProvisionRequested.model_validate(event.payload)
    placement = await session.get(TenantDatabasePlacement, payload.placement_id)
    organization = await session.get(Organization, payload.tenant_id)
    if placement is None or placement.tenant_id != payload.tenant_id or organization is None:
        raise CoreEventConflict("Запрос provisioning не соответствует Core placement.")
    membership = await session.scalar(
        select(Membership).where(
            Membership.tenant_id == payload.tenant_id,
            Membership.user_id == payload.owner_user_id,
            Membership.role_code == "owner",
            Membership.is_active.is_(True),
        )
    )
    if membership is None:
        raise CoreEventConflict("Владелец регистрируемой организации не подтверждён Core.")
    await enqueue_operation(
        session,
        idempotency_key=f"tenant-provision:{payload.tenant_id}",
        tenant_id=payload.tenant_id,
        placement_id=payload.placement_id,
        operation_type="provision",
        payload={
            "registration": {
                "owner_user_id": str(payload.owner_user_id),
                "organization_id": str(payload.tenant_id),
            }
        },
        requested_by=payload.owner_user_id,
        correlation_id=event.correlation_id,
    )


async def _membership_deactivated(session: AsyncSession, event: CoreOutboxEvent) -> None:
    payload = MembershipDeactivated.model_validate(event.payload)
    placement = await session.get(TenantDatabasePlacement, payload.placement_id)
    membership = await session.scalar(
        select(Membership).where(
            Membership.tenant_id == payload.tenant_id, Membership.user_id == payload.member_user_id
        )
    )
    if (
        placement is None
        or placement.tenant_id != payload.tenant_id
        or membership is None
        or membership.is_active
    ):
        raise CoreEventConflict("Деактивация не соответствует текущему Core-контексту.")
    user = await session.get(User, payload.member_user_id)
    await enqueue_operation(
        session,
        idempotency_key=f"membership-deactivation:{payload.tenant_id}:{payload.member_user_id}:{event.id}",
        tenant_id=payload.tenant_id,
        placement_id=payload.placement_id,
        operation_type="deactivate_membership",
        payload={
            "member_user_id": str(payload.member_user_id),
            "actor_id": str(payload.actor_id),
            "member_name": user.full_name if user else str(payload.member_user_id),
        },
        requested_by=payload.actor_id,
        correlation_id=event.correlation_id,
    )


def core_subscriptions() -> tuple[CoreSubscription, ...]:
    return (
        CoreSubscription(
            "core.registration_tdm.v1", ProvisionRequested.event_type, _provision_requested
        ),
        CoreSubscription(
            "core.membership_tdm.v1", MembershipDeactivated.event_type, _membership_deactivated
        ),
    )
