from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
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
    """Зафиксированное взаимодействие с клиентом."""

    __tablename__ = "activities"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('call', 'email', 'meeting', 'note', 'other')",
            name="ck_activities_kind",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "deal_id"],
            ["deals.tenant_id", "deals.id"],
            ondelete="RESTRICT",
            name="fk_activities_deal_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "company_id"],
            ["companies.tenant_id", "companies.id"],
            ondelete="RESTRICT",
            name="fk_activities_company_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "contact_id"],
            ["contacts.tenant_id", "contacts.id"],
            ondelete="RESTRICT",
            name="fk_activities_contact_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "lead_id"],
            ["leads.tenant_id", "leads.id"],
            ondelete="RESTRICT",
            name="fk_activities_lead_tenant",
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
    author_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    deal_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    company_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    contact_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    lead_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    deal_title_snapshot: Mapped[str | None] = mapped_column(String(500), nullable=True)
    company_name_snapshot: Mapped[str | None] = mapped_column(String(500), nullable=True)
    contact_name_snapshot: Mapped[str | None] = mapped_column(String(500), nullable=True)
    lead_title_snapshot: Mapped[str | None] = mapped_column(String(500), nullable=True)


class Comment(TenantEntityMixin, Base):
    """Комментарий к одной CRM-сущности; snapshot сохраняет цель после её удаления."""

    __tablename__ = "comments"
    __table_args__ = (
        CheckConstraint(
            "(((deal_id IS NOT NULL)::int + (company_id IS NOT NULL)::int "
            "+ (contact_id IS NOT NULL)::int + (lead_id IS NOT NULL)::int = 1 "
            "AND target_type IS NULL AND target_name IS NULL) OR "
            "((deal_id IS NULL)::int + (company_id IS NULL)::int "
            "+ (contact_id IS NULL)::int + (lead_id IS NULL)::int = 4 "
            "AND target_type IN ('deal', 'company', 'contact', 'lead') "
            "AND target_name IS NOT NULL))",
            name="ck_comments_single_target_or_snapshot",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "deal_id"],
            ["deals.tenant_id", "deals.id"],
            ondelete="RESTRICT",
            name="fk_comments_deal_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "company_id"],
            ["companies.tenant_id", "companies.id"],
            ondelete="RESTRICT",
            name="fk_comments_company_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "contact_id"],
            ["contacts.tenant_id", "contacts.id"],
            ondelete="RESTRICT",
            name="fk_comments_contact_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "lead_id"],
            ["leads.tenant_id", "leads.id"],
            ondelete="RESTRICT",
            name="fk_comments_lead_tenant",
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
    deal_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    company_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    contact_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    lead_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    target_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    target_name: Mapped[str | None] = mapped_column(String(500), nullable=True)
