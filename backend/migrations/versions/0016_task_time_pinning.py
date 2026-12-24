"""Время выполнения, закрепление и отключение уведомлений для задач."""

import sqlalchemy as sa
from alembic import op

revision = "0016_task_time_pinning"
down_revision = "0015_task_roles"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "tasks",
        sa.Column(
            "time_spent_minutes",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
    )
    op.add_column(
        "tasks",
        sa.Column("is_pinned", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.add_column(
        "tasks",
        sa.Column("is_muted", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.create_check_constraint("ck_tasks_time_spent_minutes", "tasks", "time_spent_minutes >= 0")


def downgrade() -> None:
    op.drop_constraint("ck_tasks_time_spent_minutes", "tasks", type_="check")
    op.drop_column("tasks", "is_muted")
    op.drop_column("tasks", "is_pinned")
    op.drop_column("tasks", "time_spent_minutes")
