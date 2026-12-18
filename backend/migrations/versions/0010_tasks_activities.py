"""Задачи, активности и комментарии: рабочий контур этапа 3 (п.7-п.8)."""

import sqlalchemy as sa
from alembic import op

revision = "0010_tasks_activities"
down_revision = "0009_deal_participants"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "tasks",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "tenant_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("priority", sa.String(length=10), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "owner_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "deal_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("deals.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "company_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("companies.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "contact_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("contacts.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "lead_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("leads.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "status IN ('open', 'in_progress', 'done', 'canceled')", name="ck_tasks_status"
        ),
        sa.CheckConstraint("priority IN ('low', 'normal', 'high')", name="ck_tasks_priority"),
    )
    op.create_index("ix_tasks_tenant_id_status", "tasks", ["tenant_id", "status"])
    op.create_index("ix_tasks_tenant_id_due_date", "tasks", ["tenant_id", "due_date"])
    op.create_index("ix_tasks_tenant_id_deal_id", "tasks", ["tenant_id", "deal_id"])

    op.create_table(
        "activities",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "tenant_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column(
            "happened_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "author_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("author_name", sa.String(length=200), nullable=True),
        sa.Column(
            "deal_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("deals.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "company_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("companies.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "contact_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("contacts.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "lead_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("leads.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "kind IN ('call', 'email', 'meeting', 'note', 'other')", name="ck_activities_kind"
        ),
    )
    op.create_index(
        "ix_activities_tenant_id_happened_at", "activities", ["tenant_id", "happened_at"]
    )
    op.create_index("ix_activities_tenant_id_deal_id", "activities", ["tenant_id", "deal_id"])

    op.create_table(
        "comments",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "tenant_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column(
            "author_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("author_name", sa.String(length=200), nullable=True),
        sa.Column(
            "deal_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("deals.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column(
            "company_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("companies.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column(
            "contact_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("contacts.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column(
            "lead_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("leads.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "(deal_id IS NOT NULL)::int + (company_id IS NOT NULL)::int "
            "+ (contact_id IS NOT NULL)::int + (lead_id IS NOT NULL)::int = 1",
            name="ck_comments_single_target",
        ),
    )
    op.create_index("ix_comments_tenant_id_deal_id", "comments", ["tenant_id", "deal_id"])
    op.create_index("ix_comments_tenant_id_company_id", "comments", ["tenant_id", "company_id"])
    op.create_index("ix_comments_tenant_id_contact_id", "comments", ["tenant_id", "contact_id"])
    op.create_index("ix_comments_tenant_id_lead_id", "comments", ["tenant_id", "lead_id"])


def downgrade() -> None:
    for index, table in (
        ("ix_comments_tenant_id_lead_id", "comments"),
        ("ix_comments_tenant_id_contact_id", "comments"),
        ("ix_comments_tenant_id_company_id", "comments"),
        ("ix_comments_tenant_id_deal_id", "comments"),
    ):
        op.drop_index(index, table_name=table)
    op.drop_table("comments")
    op.drop_index("ix_activities_tenant_id_deal_id", table_name="activities")
    op.drop_index("ix_activities_tenant_id_happened_at", table_name="activities")
    op.drop_table("activities")
    op.drop_index("ix_tasks_tenant_id_deal_id", table_name="tasks")
    op.drop_index("ix_tasks_tenant_id_due_date", table_name="tasks")
    op.drop_index("ix_tasks_tenant_id_status", table_name="tasks")
    op.drop_table("tasks")
