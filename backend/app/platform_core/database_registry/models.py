"""Platform Core registry of PostgreSQL clusters and tenant database placements."""

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import CoreBase, TenantBase


class DatabaseCluster(CoreBase):
    __tablename__ = "database_clusters"
    __table_args__ = (
        UniqueConstraint("code", name="uq_database_clusters_code"),
        CheckConstraint("port BETWEEN 1 AND 65535", name="port"),
        CheckConstraint(
            "ssl_mode IN ('disable', 'prefer', 'require', 'verify-ca', 'verify-full')",
            name="ssl_mode",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    host: Mapped[str] = mapped_column(String(255), nullable=False)
    port: Mapped[int] = mapped_column(Integer, nullable=False, default=5432, server_default="5432")
    ssl_mode: Mapped[str] = mapped_column(
        String(16), nullable=False, default="require", server_default=text("'require'")
    )
    provisioning_secret_ref: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class TenantDatabasePlacement(CoreBase):
    """Current database placement for one tenant; credentials are referenced, never stored."""

    __tablename__ = "tenant_database_placements"
    __table_args__ = (
        UniqueConstraint("tenant_id", name="uq_tenant_database_placements_tenant"),
        UniqueConstraint(
            "cluster_id",
            "database_name",
            name="uq_tenant_database_placements_cluster_database",
        ),
        CheckConstraint(
            "status IN ('provisioning', 'ready', 'moving', 'restoring', "
            "'quarantined', 'deleting', 'failed')",
            name="status",
        ),
        CheckConstraint(
            "credential_version > 0",
            name="credential_version",
        ),
        CheckConstraint(
            "placement_version > 0",
            name="placement_version",
        ),
        Index("ix_tenant_database_placements_status", "status"),
        Index("ix_tenant_database_placements_cluster", "cluster_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    cluster_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("database_clusters.id", ondelete="RESTRICT"),
        nullable=False,
    )
    database_name: Mapped[str] = mapped_column(String(63), nullable=False)
    secret_ref: Mapped[str] = mapped_column(String(255), nullable=False)
    migration_secret_ref: Mapped[str] = mapped_column(String(255), nullable=False)
    credential_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1"
    )
    placement_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1"
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="provisioning", server_default=text("'provisioning'")
    )
    ready_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class TenantDatabaseOperation(CoreBase):
    """Durable, idempotent control-plane work item for tenant database lifecycle."""

    __tablename__ = "tenant_database_operations"
    __table_args__ = (
        UniqueConstraint("idempotency_key", name="uq_tenant_database_operations_idempotency"),
        CheckConstraint(
            "operation_type IN ('provision', 'migrate', 'validate', 'backup', "
            "'restore', 'move', 'decommission', 'deactivate_membership')",
            name="type",
        ),
        CheckConstraint(
            "status IN ('queued', 'running', 'retry', 'succeeded', 'failed', 'cancelled')",
            name="status",
        ),
        CheckConstraint("attempt_count >= 0", name="attempt_count"),
        CheckConstraint("max_attempts > 0", name="max_attempts"),
        CheckConstraint("jsonb_typeof(payload) = 'object'", name="payload"),
        Index(
            "ix_tenant_database_operations_due",
            "status",
            "available_at",
            "created_at",
        ),
        Index(
            "ix_tenant_database_operations_lease",
            "status",
            "lease_expires_at",
        ),
        Index("ix_tenant_database_operations_tenant_created", "tenant_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    idempotency_key: Mapped[str] = mapped_column(String(160), nullable=False)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    placement_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "tenant_database_placements.id", name="fk_tdm_operations_placement", ondelete="RESTRICT"
        ),
        nullable=False,
    )
    operation_type: Mapped[str] = mapped_column(String(24), nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="queued", server_default=text("'queued'")
    )
    payload: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    result: Mapped[dict[str, object] | None] = mapped_column(JSONB, nullable=True)
    attempt_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    max_attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=8, server_default="8"
    )
    available_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    lease_owner: Mapped[str | None] = mapped_column(String(120), nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    correlation_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    requested_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class TenantDatabaseIdentity(TenantBase):
    """Immutable marker proving which tenant and placement own this physical database."""

    __tablename__ = "tenant_database_identity"
    __table_args__ = (
        CheckConstraint("singleton_id = 1", name="singleton"),
        UniqueConstraint("tenant_id", name="uq_tenant_database_identity_tenant"),
        UniqueConstraint("placement_id", name="uq_tenant_database_identity_placement"),
        UniqueConstraint("database_instance_id", name="uq_tenant_database_identity_instance"),
    )

    singleton_id: Mapped[int] = mapped_column(
        SmallInteger, primary_key=True, default=1, server_default="1"
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    placement_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    database_instance_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), nullable=False, default=uuid.uuid4
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
