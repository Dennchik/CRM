"""Роли участников задач и дополнительные рабочие статусы."""

import sqlalchemy as sa
from alembic import op

revision = "0015_task_roles"
down_revision = "0014_rename_deal_outcomes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "tasks",
        sa.Column(
            "creator_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_unique_constraint("uq_tasks_tenant_id_id", "tasks", ["tenant_id", "id"])
    op.drop_constraint("ck_tasks_status", "tasks", type_="check")
    op.create_check_constraint(
        "ck_tasks_status",
        "tasks",
        "status IN ('open', 'in_progress', 'review', 'deferred', 'done', 'canceled')",
    )
    op.create_table(
        "task_participants",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "tenant_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("task_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column(
            "user_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "task_id"],
            ["tasks.tenant_id", "tasks.id"],
            ondelete="CASCADE",
            name="fk_task_participants_tenant_task",
        ),
        sa.CheckConstraint("role IN ('helper', 'observer')", name="ck_task_participants_role"),
        sa.UniqueConstraint(
            "tenant_id", "task_id", "user_id", "role", name="uq_task_participants_member_role"
        ),
    )
    op.create_index(
        "ix_task_participants_tenant_user_role",
        "task_participants",
        ["tenant_id", "user_id", "role"],
    )


def downgrade() -> None:
    op.drop_index("ix_task_participants_tenant_user_role", table_name="task_participants")
    op.drop_table("task_participants")
    op.drop_constraint("ck_tasks_status", "tasks", type_="check")
    tasks = sa.table("tasks", sa.column("status", sa.String()))
    op.execute(
        sa.update(tasks).where(tasks.c.status.in_(("review", "deferred"))).values(status="open")
    )
    op.create_check_constraint(
        "ck_tasks_status", "tasks", "status IN ('open', 'in_progress', 'done', 'canceled')"
    )
    op.drop_constraint("uq_tasks_tenant_id_id", "tasks", type_="unique")
    op.drop_column("tasks", "creator_id")
