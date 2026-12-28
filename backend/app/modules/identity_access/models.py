"""Compatibility exports and tenant-local membership lifecycle records."""

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.platform_core.identity.models import (
    AuthSession,  # noqa: F401
    Membership,  # noqa: F401
    Organization,  # noqa: F401
    User,  # noqa: F401
)


class MembershipDeactivationNotice(Base):
    """Единое уведомление владельцу и администраторам о старых назначениях."""

    __tablename__ = "membership_deactivation_notices"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "membership_user_id", name="uq_membership_deactivation_notice_membership"
        ),
        UniqueConstraint("tenant_id", "id", name="uq_membership_deactivation_notice_tenant_id"),
        ForeignKeyConstraint(
            ["tenant_id", "membership_user_id"],
            ["memberships.tenant_id", "memberships.user_id"],
            ondelete="RESTRICT",
            name="fk_membership_deactivation_notice_membership",
        ),
        Index("ix_membership_deactivation_notices_tenant_status", "tenant_id", "status"),
        CheckConstraint(
            "status IN ('open', 'resolved')", name="ck_membership_deactivation_notice_status"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    membership_user_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    member_name: Mapped[str] = mapped_column(String(160), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="open", server_default=text("'open'")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class MembershipDeactivationAssignment(Base):
    """Одна сохранённая роль назначения, требующая ручной обработки."""

    __tablename__ = "membership_deactivation_assignments"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "notice_id"],
            ["membership_deactivation_notices.tenant_id", "membership_deactivation_notices.id"],
            ondelete="CASCADE",
            name="fk_membership_deactivation_assignment_notice",
        ),
        UniqueConstraint(
            "notice_id",
            "assignment_type",
            "entity_id",
            "role",
            name="uq_membership_deactivation_assignment",
        ),
        Index("ix_membership_deactivation_assignments_notice", "tenant_id", "notice_id"),
        CheckConstraint(
            (
                "assignment_type IN ('deal_owner', 'deal_participant', "
                "'task_owner', 'task_participant')"
            ),
            name="ck_membership_deactivation_assignment_type",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    notice_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    assignment_type: Mapped[str] = mapped_column(String(32), nullable=False)
    entity_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    assigned_user_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    role: Mapped[str | None] = mapped_column(String(20), nullable=True)
    entity_title: Mapped[str] = mapped_column(String(500), nullable=False)
    is_processed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    new_assignee_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
