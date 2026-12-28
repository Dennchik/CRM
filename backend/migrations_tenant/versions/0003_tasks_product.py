"""Tasks product schema; requires CRM schema (crm_0001).

Revision ID: tasks_0001
Revises: crm_0001
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "tasks_0001"
down_revision: Union[str, None] = "crm_0001"
branch_labels: Union[str, Sequence[str], None] = ("product_tasks",)
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "projects", sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_projects"),
        sa.UniqueConstraint("tenant_id", "name", name="uq_projects_tenant_name"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_projects_tenant_id_id"),
    )
    op.create_index("ix_projects_tenant_id_name", "projects", ["tenant_id", "name"], unique=False)

    op.create_table(
        "tags", sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_tags"),
        sa.UniqueConstraint("tenant_id", "name", name="uq_tags_tenant_name"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_tags_tenant_id_id"),
    )
    op.create_index("ix_tags_tenant_id_name", "tags", ["tenant_id", "name"], unique=False)

    op.create_table(
        "task_templates", sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("priority", sa.String(length=10), nullable=False),
        sa.CheckConstraint("status IN ('open', 'in_progress', 'review', 'deferred', 'done', 'canceled')", name="ck_task_templates_ck_task_templates_status"),
        sa.CheckConstraint("priority IN ('low', 'normal', 'high')", name="ck_task_templates_ck_task_templates_priority"),
        sa.PrimaryKeyConstraint("id", name="pk_task_templates"),
        sa.UniqueConstraint("tenant_id", "name", name="uq_task_templates_tenant_name"),
    )
    op.create_index("ix_task_templates_tenant_id_name", "task_templates", ["tenant_id", "name"], unique=False)

    op.create_table(
        "tasks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("archived_by", sa.Uuid(), nullable=True),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("priority", sa.String(length=10), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("time_spent_minutes", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("is_pinned", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("is_muted", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=True),
        sa.Column("creator_id", sa.Uuid(), nullable=True),
        sa.Column("deal_id", sa.Uuid(), nullable=True),
        sa.Column("project_id", sa.Uuid(), nullable=True),
        sa.Column("company_id", sa.Uuid(), nullable=True),
        sa.Column("contact_id", sa.Uuid(), nullable=True),
        sa.Column("lead_id", sa.Uuid(), nullable=True),
        sa.CheckConstraint("status IN ('open', 'in_progress', 'review', 'deferred', 'done', 'canceled')", name="ck_tasks_ck_tasks_status"),
        sa.CheckConstraint("priority IN ('low', 'normal', 'high')", name="ck_tasks_ck_tasks_priority"),
        sa.CheckConstraint("time_spent_minutes >= 0", name="ck_tasks_ck_tasks_time_spent_minutes"),
        sa.ForeignKeyConstraint(["tenant_id", "deal_id"], ["deals.tenant_id", "deals.id"], name="fk_tasks_deal_tenant", ondelete="SET NULL (deal_id)"),
        sa.ForeignKeyConstraint(["tenant_id", "project_id"], ["projects.tenant_id", "projects.id"], name="fk_tasks_project_tenant", ondelete="SET NULL (project_id)"),
        sa.ForeignKeyConstraint(["tenant_id", "company_id"], ["companies.tenant_id", "companies.id"], name="fk_tasks_company_tenant", ondelete="SET NULL (company_id)"),
        sa.ForeignKeyConstraint(["tenant_id", "contact_id"], ["contacts.tenant_id", "contacts.id"], name="fk_tasks_contact_tenant", ondelete="SET NULL (contact_id)"),
        sa.ForeignKeyConstraint(["tenant_id", "lead_id"], ["leads.tenant_id", "leads.id"], name="fk_tasks_lead_tenant", ondelete="SET NULL (lead_id)"),
        sa.PrimaryKeyConstraint("id", name="pk_tasks"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_tasks_tenant_id_id"),
    )
    op.create_index("ix_tasks_tenant_id_status", "tasks", ["tenant_id", "status"], unique=False)
    op.create_index("ix_tasks_tenant_id_due_date", "tasks", ["tenant_id", "due_date"], unique=False)
    op.create_index("ix_tasks_tenant_id_deal_id", "tasks", ["tenant_id", "deal_id"], unique=False)

    op.create_table(
        "task_tags", sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column("tag_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id", "task_id"], ["tasks.tenant_id", "tasks.id"], name="fk_task_tags_task_tenant", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tenant_id", "tag_id"], ["tags.tenant_id", "tags.id"], name="fk_task_tags_tag_tenant", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_task_tags"),
        sa.UniqueConstraint("tenant_id", "task_id", "tag_id", name="uq_task_tags_task_tag"),
    )
    op.create_index("ix_task_tags_tenant_id_task", "task_tags", ["tenant_id", "task_id"], unique=False)

    op.create_table(
        "task_participants", sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.CheckConstraint("role IN ('helper', 'observer')", name="ck_task_participants_ck_task_participants_role"),
        sa.ForeignKeyConstraint(["tenant_id", "task_id"], ["tasks.tenant_id", "tasks.id"], name="fk_task_participants_tenant_task", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_task_participants"),
        sa.UniqueConstraint("tenant_id", "task_id", "user_id", "role", name="uq_task_participants_member_role"),
    )
    op.create_index("ix_task_participants_tenant_user_role", "task_participants", ["tenant_id", "user_id", "role"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_task_participants_tenant_user_role", table_name="task_participants")
    op.drop_table("task_participants")
    op.drop_index("ix_task_tags_tenant_id_task", table_name="task_tags")
    op.drop_table("task_tags")
    op.drop_index("ix_tasks_tenant_id_deal_id", table_name="tasks")
    op.drop_index("ix_tasks_tenant_id_due_date", table_name="tasks")
    op.drop_index("ix_tasks_tenant_id_status", table_name="tasks")
    op.drop_table("tasks")
    op.drop_index("ix_task_templates_tenant_id_name", table_name="task_templates")
    op.drop_table("task_templates")
    op.drop_index("ix_tags_tenant_id_name", table_name="tags")
    op.drop_table("tags")
    op.drop_index("ix_projects_tenant_id_name", table_name="projects")
    op.drop_table("projects")
