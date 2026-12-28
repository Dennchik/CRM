from datetime import date, datetime
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import ArchivableMixin, TenantEntityMixin

TASK_STATUSES = ("open", "in_progress", "review", "deferred", "done", "canceled")
TASK_PRIORITIES = ("low", "normal", "high")


class Project(TenantEntityMixin, Base):
    """Проект задачи: одна задача — не более одного проекта (MVP)."""

    __tablename__ = "projects"
    __table_args__ = (
        UniqueConstraint("tenant_id", "name", name="uq_projects_tenant_name"),
        UniqueConstraint("tenant_id", "id", name="uq_projects_tenant_id_id"),
        Index("ix_projects_tenant_id_name", "tenant_id", "name"),
    )

    name: Mapped[str] = mapped_column(String(200), nullable=False)


class Tag(TenantEntityMixin, Base):
    __tablename__ = "tags"
    __table_args__ = (
        UniqueConstraint("tenant_id", "name", name="uq_tags_tenant_name"),
        UniqueConstraint("tenant_id", "id", name="uq_tags_tenant_id_id"),
        Index("ix_tags_tenant_id_name", "tenant_id", "name"),
    )

    name: Mapped[str] = mapped_column(String(100), nullable=False)


class TaskTag(TenantEntityMixin, Base):
    __tablename__ = "task_tags"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "task_id"],
            ["tasks.tenant_id", "tasks.id"],
            ondelete="CASCADE",
            name="fk_task_tags_task_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "tag_id"],
            ["tags.tenant_id", "tags.id"],
            ondelete="CASCADE",
            name="fk_task_tags_tag_tenant",
        ),
        UniqueConstraint("tenant_id", "task_id", "tag_id", name="uq_task_tags_task_tag"),
        Index("ix_task_tags_tenant_id_task", "tenant_id", "task_id"),
    )

    task_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    tag_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)


class TaskTemplate(TenantEntityMixin, Base):
    """Шаблон новой задачи: заранее заданные название, описание, статус и приоритет."""

    __tablename__ = "task_templates"
    __table_args__ = (
        UniqueConstraint("tenant_id", "name", name="uq_task_templates_tenant_name"),
        CheckConstraint(
            "status IN ('open', 'in_progress', 'review', 'deferred', 'done', 'canceled')",
            name="ck_task_templates_status",
        ),
        CheckConstraint(
            "priority IN ('low', 'normal', 'high')",
            name="ck_task_templates_priority",
        ),
        Index("ix_task_templates_tenant_id_name", "tenant_id", "name"),
    )

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="open")
    priority: Mapped[str] = mapped_column(String(10), nullable=False, default="normal")


class Task(ArchivableMixin, TenantEntityMixin, Base):
    __tablename__ = "tasks"
    __table_args__ = (
        CheckConstraint(
            "status IN ('open', 'in_progress', 'review', 'deferred', 'done', 'canceled')",
            name="ck_tasks_status",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "owner_id"],
            ["memberships.tenant_id", "memberships.user_id"],
            ondelete="RESTRICT",
            name="fk_tasks_owner_membership",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "deal_id"],
            ["deals.tenant_id", "deals.id"],
            ondelete="SET NULL (deal_id)",
            name="fk_tasks_deal_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "project_id"],
            ["projects.tenant_id", "projects.id"],
            ondelete="SET NULL (project_id)",
            name="fk_tasks_project_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "company_id"],
            ["companies.tenant_id", "companies.id"],
            ondelete="SET NULL (company_id)",
            name="fk_tasks_company_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "contact_id"],
            ["contacts.tenant_id", "contacts.id"],
            ondelete="SET NULL (contact_id)",
            name="fk_tasks_contact_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "lead_id"],
            ["leads.tenant_id", "leads.id"],
            ondelete="SET NULL (lead_id)",
            name="fk_tasks_lead_tenant",
        ),
        UniqueConstraint("tenant_id", "id", name="uq_tasks_tenant_id_id"),
        CheckConstraint(
            "priority IN ('low', 'normal', 'high')",
            name="ck_tasks_priority",
        ),
        CheckConstraint("time_spent_minutes >= 0", name="ck_tasks_time_spent_minutes"),
        Index("ix_tasks_tenant_id_status", "tenant_id", "status"),
        Index("ix_tasks_tenant_id_due_date", "tenant_id", "due_date"),
        Index("ix_tasks_tenant_id_deal_id", "tenant_id", "deal_id"),
    )

    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="open")
    priority: Mapped[str] = mapped_column(String(10), nullable=False, default="normal")
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Общее затраченное время (минуты): вносится вручную, трекинг — позже.
    time_spent_minutes: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    # Закреплённые задачи поднимаются наверх списка; mute — флаг для будущих уведомлений.
    is_pinned: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    is_muted: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    # Исполнитель — активный сотрудник организации (проверяется в сервисе).
    owner_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    creator_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    deal_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    project_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    company_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    contact_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    lead_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)


class TaskParticipant(TenantEntityMixin, Base):
    """Помощник или наблюдатель задачи в пределах организации."""

    __tablename__ = "task_participants"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "task_id"],
            ["tasks.tenant_id", "tasks.id"],
            ondelete="CASCADE",
            name="fk_task_participants_tenant_task",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "user_id"],
            ["memberships.tenant_id", "memberships.user_id"],
            ondelete="RESTRICT",
            name="fk_task_participants_membership",
        ),
        CheckConstraint("role IN ('helper', 'observer')", name="ck_task_participants_role"),
        UniqueConstraint(
            "tenant_id", "task_id", "user_id", "role", name="uq_task_participants_member_role"
        ),
        Index("ix_task_participants_tenant_user_role", "tenant_id", "user_id", "role"),
    )

    task_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    user_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False)
