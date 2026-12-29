"""Постоянные решения об удалении и действующие запреты в центральной базе."""

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import CoreBase


class TenantLegalHold(CoreBase):
    __tablename__ = "tenant_legal_holds"
    __table_args__ = (
        CheckConstraint(
            "(released_at IS NULL AND released_by IS NULL AND release_reason IS NULL) OR "
            "(released_at IS NOT NULL AND released_by IS NOT NULL "
            "AND release_reason IS NOT NULL AND length(release_reason)>=8)",
            name="release_complete",
        ),
        Index("ix_tenant_legal_holds_active", "tenant_id", "released_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"), nullable=False)
    reference: Mapped[str] = mapped_column(String(160), nullable=False)
    reason: Mapped[str] = mapped_column(String(1000), nullable=False)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    released_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    release_reason: Mapped[str | None] = mapped_column(String(1000))


class TenantDeletionApproval(CoreBase):
    __tablename__ = "tenant_deletion_approvals"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending','approved','rejected','revoked','executing','executed')",
            name="status",
        ),
        CheckConstraint("placement_version>0", name="placement_version"),
        CheckConstraint("expires_at>created_at", name="expires_at"),
        CheckConstraint("approved_by IS NULL OR approved_by<>requested_by", name="dual_control"),
        CheckConstraint("jsonb_typeof(target_payload)='object'", name="target_payload"),
        CheckConstraint(
            "status NOT IN ('approved','executing','executed') OR "
            "(approved_by IS NOT NULL AND approved_at IS NOT NULL "
            "AND approved_reason IS NOT NULL AND length(approved_reason)>=8)",
            name="approved",
        ),
        CheckConstraint(
            "status NOT IN ('rejected','revoked') OR (closed_by IS NOT NULL "
            "AND closed_at IS NOT NULL AND close_reason IS NOT NULL AND length(close_reason)>=8)",
            name="closed",
        ),
        CheckConstraint(
            "status NOT IN ('executing','executed') OR "
            "(operation_id IS NOT NULL AND execution_started_at IS NOT NULL)",
            name="execution",
        ),
        UniqueConstraint("operation_id", name="uq_tenant_deletion_approval_operation"),
        Index("ix_tenant_deletion_approvals_tenant", "tenant_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"), nullable=False)
    placement_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenant_database_placements.id"),
        nullable=False,
    )
    placement_version: Mapped[int] = mapped_column(Integer, nullable=False)
    reference: Mapped[str] = mapped_column(String(160), nullable=False)
    reason: Mapped[str] = mapped_column(String(1000), nullable=False)
    target_payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    retention_not_before: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    requested_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    approved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approved_reason: Mapped[str | None] = mapped_column(String(1000))
    closed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    close_reason: Mapped[str | None] = mapped_column(String(1000))
    operation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("tenant_database_operations.id")
    )
    execution_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
