"""Версионированные минимальные payload Core-событий без паролей и токенов."""

from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class CorePayload(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    event_type: ClassVar[str]
    tenant_id: UUID


class ProvisionRequested(CorePayload):
    event_type = "tenant.database.provision_requested.v1"
    placement_id: UUID
    owner_user_id: UUID


class MembershipDeactivated(CorePayload):
    event_type = "platform.membership.deactivated.v1"
    placement_id: UUID
    member_user_id: UUID
    actor_id: UUID


class OperationCompleted(CorePayload):
    event_type = "platform.tenant.operation_completed.v1"
    operation_id: UUID
    placement_id: UUID
    operation_type: str


class PlacementChanged(CorePayload):
    event_type = "platform.tenant.placement_changed.v1"
    placement_id: UUID
    placement_version: int


CORE_PAYLOADS: dict[str, type[CorePayload]] = {
    model.event_type: model
    for model in (ProvisionRequested, MembershipDeactivated, OperationCompleted, PlacementChanged)
}
