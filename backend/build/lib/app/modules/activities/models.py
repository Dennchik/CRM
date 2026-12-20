from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import TenantEntityMixin

ACTIVITY_KINDS = ("call", "email", "meeting", "note", "other")


class Activity(TenantEntityMixin, Base):
    """Зафиксированное взаимодействие с клиентом (звонок, письмо, встреча...)."""

    __tablename__ = "activities"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('call', 'email', 'meeting', 'note', 'other')",
            name="ck_activities_kind",
        ),
        Index("ix_activities_tenant_id_happened_at", "tenant_id", "happened_at"),
        Index("ix_activities_tenant_id_deal_id", "tenant_id", "deal_id"),
    )

    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    happened_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    author_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    # Снимок имени автора: лента остаётся читаемой после удаления пользователя.
    author_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    deal_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("deals.id", ondelete="SET NULL"), nullable=True
    )
    company_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("companies.id", ondelete="SET NULL"), nullable=True
    )
    contact_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("contacts.id", ondelete="SET NULL"), nullable=True
    )
    lead_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("leads.id", ondelete="SET NULL"), nullable=True
    )


class Comment(TenantEntityMixin, Base):
    """Комментарий ровно к одной сущности: сделка, компания, контакт или лид."""

    __tablename__ = "comments"
    __table_args__ = (
        CheckConstraint(
            "(deal_id IS NOT NULL)::int + (company_id IS NOT NULL)::int "
            "+ (contact_id IS NOT NULL)::int + (lead_id IS NOT NULL)::int = 1",
            name="ck_comments_single_target",
        ),
        Index("ix_comments_tenant_id_deal_id", "tenant_id", "deal_id"),
        Index("ix_comments_tenant_id_company_id", "tenant_id", "company_id"),
        Index("ix_comments_tenant_id_contact_id", "tenant_id", "contact_id"),
        Index("ix_comments_tenant_id_lead_id", "tenant_id", "lead_id"),
    )

    body: Mapped[str] = mapped_column(Text, nullable=False)
    author_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    author_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    deal_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("deals.id", ondelete="CASCADE"), nullable=True
    )
    company_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=True
    )
    contact_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("contacts.id", ondelete="CASCADE"), nullable=True
    )
    lead_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("leads.id", ondelete="CASCADE"), nullable=True
    )
