import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ProductRelationship(Base):
    """Дополнительная гибкая связь между объектами двух продуктов."""

    __tablename__ = "product_relationships"
    __table_args__ = (
        CheckConstraint(
            "definition_version > 0", name="ck_product_relationships_definition_version"
        ),
        CheckConstraint(
            "length(trim(source_product)) > 0", name="ck_product_relationships_source_product"
        ),
        CheckConstraint(
            "length(trim(source_type)) > 0", name="ck_product_relationships_source_type"
        ),
        CheckConstraint(
            "length(trim(target_product)) > 0", name="ck_product_relationships_target_product"
        ),
        CheckConstraint(
            "length(trim(target_type)) > 0", name="ck_product_relationships_target_type"
        ),
        CheckConstraint(
            "length(trim(relation_code)) > 0", name="ck_product_relationships_relation_code"
        ),
        CheckConstraint(
            "jsonb_typeof(metadata) = 'object'", name="ck_product_relationships_metadata_object"
        ),
        CheckConstraint(
            "source_snapshot IS NULL OR jsonb_typeof(source_snapshot) = 'object'",
            name="ck_product_relationships_source_snapshot_object",
        ),
        CheckConstraint(
            "target_snapshot IS NULL OR jsonb_typeof(target_snapshot) = 'object'",
            name="ck_product_relationships_target_snapshot_object",
        ),
        Index(
            "uq_product_relationships_active_pair",
            "tenant_id",
            "relation_code",
            "source_product",
            "source_type",
            "source_id",
            "target_product",
            "target_type",
            "target_id",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index(
            "ix_product_relationships_source",
            "tenant_id",
            "source_product",
            "source_type",
            "source_id",
            "relation_code",
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index(
            "ix_product_relationships_target",
            "tenant_id",
            "target_product",
            "target_type",
            "target_id",
            "relation_code",
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index("ix_product_relationships_tenant_created", "tenant_id", "created_at"),
        Index(
            "ix_product_relationships_deleted_at",
            "deleted_at",
            postgresql_where=text("deleted_at IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )
    relation_code: Mapped[str] = mapped_column(String(100), nullable=False)
    definition_version: Mapped[int] = mapped_column(Integer, nullable=False)

    source_product: Mapped[str] = mapped_column(String(64), nullable=False)
    source_type: Mapped[str] = mapped_column(String(64), nullable=False)
    source_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)

    target_product: Mapped[str] = mapped_column(String(64), nullable=False)
    target_type: Mapped[str] = mapped_column(String(64), nullable=False)
    target_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)

    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )

    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    archived_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    deleted_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    source_deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    target_deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    source_snapshot: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB(none_as_null=True), nullable=True
    )
    target_snapshot: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB(none_as_null=True), nullable=True
    )


class TenantRelationshipPolicy(Base):
    """Разрешение организации на использование конкретного типа отношений."""

    __tablename__ = "tenant_relationship_policies"
    __table_args__ = (Index("ix_tenant_relationship_policies_enabled", "tenant_id", "is_enabled"),)

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        primary_key=True,
    )
    relation_code: Mapped[str] = mapped_column(String(100), primary_key=True)
    is_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    changed_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class RelationshipLifecycleEvent(Base):
    """Неизменяемая история lifecycle-события typed или generic отношения."""

    __tablename__ = "relationship_lifecycle_events"
    __table_args__ = (
        CheckConstraint(
            "endpoint_side IN ('source', 'target')",
            name="ck_relationship_lifecycle_events_endpoint_side",
        ),
        CheckConstraint(
            "policy IN ('restrict', 'preserve_tombstone', 'detach')",
            name="ck_relationship_lifecycle_events_policy",
        ),
        CheckConstraint(
            "snapshot_schema_version > 0",
            name="ck_relationship_lifecycle_events_snapshot_version",
        ),
        CheckConstraint(
            "jsonb_typeof(endpoint_snapshot) = 'object'",
            name="ck_relationship_lifecycle_events_snapshot_object",
        ),
        Index(
            "ix_relationship_lifecycle_events_source",
            "tenant_id",
            "source_product",
            "source_type",
            "source_id",
        ),
        Index(
            "ix_relationship_lifecycle_events_target",
            "tenant_id",
            "target_product",
            "target_type",
            "target_id",
        ),
        Index("ix_relationship_lifecycle_events_occurred_at", "occurred_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    operation_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    relationship_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    relation_code: Mapped[str] = mapped_column(String(100), nullable=False)
    definition_version: Mapped[int] = mapped_column(Integer, nullable=False)
    source_product: Mapped[str] = mapped_column(String(64), nullable=False)
    source_type: Mapped[str] = mapped_column(String(64), nullable=False)
    source_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    target_product: Mapped[str] = mapped_column(String(64), nullable=False)
    target_type: Mapped[str] = mapped_column(String(64), nullable=False)
    target_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    endpoint_side: Mapped[str] = mapped_column(String(6), nullable=False)
    policy: Mapped[str] = mapped_column(String(24), nullable=False)
    snapshot_schema_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    endpoint_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    reason: Mapped[str] = mapped_column(String(80), nullable=False)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
