"""Шаблоны задач: заготовки названия, описания, статуса и приоритета новой задачи."""

import sqlalchemy as sa
from alembic import op

revision = "0018_task_templates"
down_revision = "0017_task_projects_tags"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "task_templates",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "tenant_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("priority", sa.String(length=10), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "status IN ('open', 'in_progress', 'review', 'deferred', 'done', 'canceled')",
            name="ck_task_templates_status",
        ),
        sa.CheckConstraint(
            "priority IN ('low', 'normal', 'high')", name="ck_task_templates_priority"
        ),
        sa.UniqueConstraint("tenant_id", "name", name="uq_task_templates_tenant_name"),
    )
    op.create_index("ix_task_templates_tenant_id_name", "task_templates", ["tenant_id", "name"])


def downgrade() -> None:
    op.drop_index("ix_task_templates_tenant_id_name", table_name="task_templates")
    op.drop_table("task_templates")
