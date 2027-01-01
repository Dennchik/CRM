"""Личные курсоры прочтения и явные упоминания в обсуждениях задач."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "tasks_0003"
down_revision: str = "tasks_0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "task_timeline_entries",
        sa.Column(
            "mentions", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")
        ),
    )
    op.create_index(
        "ix_task_timeline_mentions", "task_timeline_entries", ["mentions"], postgresql_using="gin"
    )
    op.create_table(
        "task_read_states",
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.BigInteger(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.clock_timestamp(),
        ),
        sa.PrimaryKeyConstraint("tenant_id", "task_id", "user_id"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "task_id"], ["tasks.tenant_id", "tasks.id"], ondelete="CASCADE"
        ),
        sa.CheckConstraint("position >= 0", name="position_nonnegative"),
    )


def downgrade() -> None:
    op.drop_table("task_read_states")
    op.drop_index("ix_task_timeline_mentions", table_name="task_timeline_entries")
    op.drop_column("task_timeline_entries", "mentions")
