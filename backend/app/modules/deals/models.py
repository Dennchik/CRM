from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    Date,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import ArchivableMixin, TenantEntityMixin

DEAL_STATUSES = ("open", "won", "lost")
PIPELINE_STAGE_OUTCOMES = ("won", "lost")


class Pipeline(TenantEntityMixin, Base):
    __tablename__ = "pipelines"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_pipelines_tenant_id_id"),
        Index("ix_pipelines_tenant_id_name", "tenant_id", "name"),
    )

    name: Mapped[str] = mapped_column(String(200), nullable=False)


class PipelineStage(TenantEntityMixin, Base):
    __tablename__ = "pipeline_stages"
    __table_args__ = (
        CheckConstraint(
            "outcome IS NULL OR outcome IN ('won', 'lost')",
            name="ck_pipeline_stages_outcome",
        ),
        UniqueConstraint("tenant_id", "id", name="uq_pipeline_stages_tenant_id_id"),
        ForeignKeyConstraint(
            ["tenant_id", "pipeline_id"],
            ["pipelines.tenant_id", "pipelines.id"],
            ondelete="CASCADE",
            name="fk_pipeline_stages_pipeline_tenant",
        ),
        Index("ix_pipeline_stages_tenant_id_pipeline", "tenant_id", "pipeline_id"),
    )

    pipeline_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    outcome: Mapped[str | None] = mapped_column(String(10), nullable=True)


class Deal(ArchivableMixin, TenantEntityMixin, Base):
    __tablename__ = "deals"
    __table_args__ = (
        CheckConstraint("status IN ('open', 'won', 'lost')", name="ck_deals_status"),
        UniqueConstraint("tenant_id", "id", name="uq_deals_tenant_id_id"),
        ForeignKeyConstraint(
            ["tenant_id", "stage_id"],
            ["pipeline_stages.tenant_id", "pipeline_stages.id"],
            ondelete="RESTRICT",
            name="fk_deals_stage_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "company_id"],
            ["companies.tenant_id", "companies.id"],
            ondelete="SET NULL (company_id)",
            name="fk_deals_company_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "contact_id"],
            ["contacts.tenant_id", "contacts.id"],
            ondelete="SET NULL (contact_id)",
            name="fk_deals_contact_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "lead_id"],
            ["leads.tenant_id", "leads.id"],
            ondelete="SET NULL (lead_id)",
            name="fk_deals_lead_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "owner_id"],
            ["memberships.tenant_id", "memberships.user_id"],
            ondelete="RESTRICT",
            name="fk_deals_owner_membership",
        ),
        Index("ix_deals_tenant_id_status", "tenant_id", "status"),
        Index("ix_deals_tenant_id_stage_id", "tenant_id", "stage_id"),
        Index("ix_deals_tenant_id_title", "tenant_id", "title"),
    )

    title: Mapped[str] = mapped_column(String(200), nullable=False)
    # Статус производен от этапа: won/lost-этап закрывает сделку, обычный — открывает.
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="open")
    stage_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    expected_close_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    company_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    contact_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    lead_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Ответственный — один из активных сотрудников организации (проверяется в сервисе).
    owner_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)


class DealParticipant(TenantEntityMixin, Base):
    """Участник или наблюдатель сделки; ответственный хранится в Deal.owner_id."""

    __tablename__ = "deal_participants"
    __table_args__ = (
        CheckConstraint(
            "role IN ('participant', 'observer')",
            name="ck_deal_participants_role",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "deal_id"],
            ["deals.tenant_id", "deals.id"],
            ondelete="CASCADE",
            name="fk_deal_participants_deal_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "user_id"],
            ["memberships.tenant_id", "memberships.user_id"],
            ondelete="RESTRICT",
            name="fk_deal_participants_membership",
        ),
        UniqueConstraint(
            "tenant_id", "deal_id", "user_id", name="uq_deal_participants_tenant_deal_user"
        ),
        Index("ix_deal_participants_tenant_id_deal", "tenant_id", "deal_id"),
    )

    deal_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    user_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False, default="participant")


class DealTransition(TenantEntityMixin, Base):
    """История переходов сделки между этапами.

    Названия этапов и автора сохраняются снимками: история остаётся читаемой
    после переименования или удаления этапа/пользователя.
    """

    __tablename__ = "deal_transitions"
    __table_args__ = (
        CheckConstraint(
            "to_status IN ('open', 'won', 'lost')",
            name="ck_deal_transitions_to_status",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "deal_id"],
            ["deals.tenant_id", "deals.id"],
            ondelete="CASCADE",
            name="fk_deal_transitions_deal_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "from_stage_id"],
            ["pipeline_stages.tenant_id", "pipeline_stages.id"],
            ondelete="SET NULL (from_stage_id)",
            name="fk_deal_transitions_from_stage_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "to_stage_id"],
            ["pipeline_stages.tenant_id", "pipeline_stages.id"],
            ondelete="SET NULL (to_stage_id)",
            name="fk_deal_transitions_to_stage_tenant",
        ),
        Index("ix_deal_transitions_tenant_id_deal", "tenant_id", "deal_id"),
    )

    deal_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    from_stage_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    to_stage_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    from_stage_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    to_stage_name: Mapped[str] = mapped_column(String(100), nullable=False)
    to_status: Mapped[str] = mapped_column(String(10), nullable=False)
    actor_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    actor_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
