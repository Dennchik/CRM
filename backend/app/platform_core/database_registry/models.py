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
    String,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import CoreBase


class DatabaseCluster(CoreBase):
    __tablename__ = "database_clusters"
    __table_args__ = (
        UniqueConstraint("code", name="uq_database_clusters_code"),
        CheckConstraint("port BETWEEN 1 AND 65535", name="ck_database_clusters_port"),
        CheckConstraint(
            "ssl_mode IN ('disable', 'prefer', 'require', 'verify-ca', 'verify-full')",
            name="ck_database_clusters_ssl_mode",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    host: Mapped[str] = mapped_column(String(255), nullable=False)
    port: Mapped[int] = mapped_column(Integer, nullable=False, default=5432, server_default="5432")
    ssl_mode: Mapped[str] = mapped_column(
        String(16), nullable=False, default="require", server_default=text("'require'")
    )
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
            name="ck_tenant_database_placements_status",
        ),
        CheckConstraint(
            "credential_version > 0",
            name="ck_tenant_database_placements_credential_version",
        ),
        CheckConstraint(
            "placement_version > 0",
            name="ck_tenant_database_placements_placement_version",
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
