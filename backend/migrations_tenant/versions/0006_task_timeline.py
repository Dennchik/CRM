"""Сообщения и действия задач. История до установки схемы не восстанавливается."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "tasks_0002"
down_revision: str = "tasks_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "task_timeline_entries",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("author_id", sa.Uuid(), nullable=False),
        sa.Column("author_name", sa.String(200), nullable=True),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("client_message_id", sa.Uuid(), nullable=True),
        sa.Column("event_code", sa.String(40), nullable=True),
        sa.Column("event_data", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.clock_timestamp(),
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "task_id"], ["tasks.tenant_id", "tasks.id"], ondelete="CASCADE"
        ),
        sa.UniqueConstraint("position"),
        sa.UniqueConstraint(
            "tenant_id",
            "task_id",
            "author_id",
            "client_message_id",
            name="uq_task_timeline_client_message",
        ),
        sa.CheckConstraint(
            "(kind = 'message' AND body IS NOT NULL "
            "AND client_message_id IS NOT NULL AND event_code IS NULL) OR "
            "(kind = 'event' AND body IS NULL "
            "AND client_message_id IS NULL AND event_code IS NOT NULL)",
            name="entry_shape",
        ),
        sa.CheckConstraint(
            "body IS NULL OR length(trim(body)) BETWEEN 1 AND 4000", name="body_length"
        ),
    )
    op.create_index(
        "ix_task_timeline_order", "task_timeline_entries", ["tenant_id", "task_id", "position"]
    )


def downgrade() -> None:
    op.drop_table("task_timeline_entries")
