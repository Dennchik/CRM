from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class EntityReference(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_code: str = Field(min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_]*$")
    entity_type: str = Field(min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_]*$")
    entity_id: UUID


class EntityPreview(BaseModel):
    product_code: str
    entity_type: str
    entity_id: UUID
    display_name: str
    route_key: str
    lifecycle_state: str = "active"


class RelationshipCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    relation_code: str = Field(min_length=1, max_length=100)
    source: EntityReference
    target: EntityReference
    metadata: dict[str, object] = Field(default_factory=dict)


class RelationshipResponse(BaseModel):
    id: UUID | None
    relation_code: str
    storage: Literal["typed", "generic"]
    definition_version: int
    source: EntityPreview
    target: EntityPreview
    metadata: dict[str, object]
    created_at: datetime
    created_by: UUID | None


class RelationshipDefinitionResponse(BaseModel):
    relation_code: str
    definition_version: int
    source_product: str
    source_type: str
    target_product: str
    target_type: str
    source_label: str
    target_label: str
    storage: str
    source_max: int | None
    target_max: int | None
    source_delete_policy: Literal["restrict", "preserve_tombstone", "detach"]
    target_delete_policy: Literal["restrict", "preserve_tombstone", "detach"]
    enabled: bool
    can_manage: bool
    can_manage_policy: bool


class RelationshipPolicyUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_enabled: bool


class RelationshipPolicyResponse(BaseModel):
    relation_code: str
    is_enabled: bool


class RelationshipLifecycleHistoryResponse(BaseModel):
    id: UUID
    operation_id: UUID
    relationship_id: UUID | None
    relation_code: str
    definition_version: int
    storage: Literal["typed", "generic"] | None
    source: EntityPreview
    target: EntityPreview
    endpoint_side: Literal["source", "target"]
    policy: Literal["restrict", "preserve_tombstone", "detach"]
    reason: str
    actor_id: UUID | None
    occurred_at: datetime
    can_restore: bool = False


class RelationshipRestoreResponse(BaseModel):
    relationship: RelationshipResponse
    restored: bool
