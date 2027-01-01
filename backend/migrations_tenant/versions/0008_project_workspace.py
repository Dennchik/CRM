"""Управление проектами, самостоятельный чат и личное прочтение без восстановления истории."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "tasks_0004"
down_revision: str = "tasks_0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("projects", sa.Column("description", sa.Text(), nullable=True))
    op.add_column("projects", sa.Column("creator_id", sa.Uuid(), nullable=True))
    op.add_column("projects", sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("projects", sa.Column("archived_by", sa.Uuid(), nullable=True))
    op.add_column(
        "projects", sa.Column("version", sa.Integer(), nullable=False, server_default="1")
    )
    op.create_check_constraint(
        op.f("ck_projects_project_version_positive"), "projects", "version > 0"
    )
    op.create_table(
        "project_timeline_entries",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("author_id", sa.Uuid(), nullable=False),
        sa.Column("author_name", sa.String(200), nullable=True),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("client_message_id", sa.Uuid(), nullable=True),
        sa.Column("event_code", sa.String(40), nullable=True),
        sa.Column("event_data", postgresql.JSONB(), nullable=False),
        sa.Column(
            "mentions", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")
        ),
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
            ["tenant_id", "project_id"], ["projects.tenant_id", "projects.id"], ondelete="CASCADE"
        ),
        sa.UniqueConstraint("position"),
        sa.UniqueConstraint(
            "tenant_id",
            "project_id",
            "author_id",
            "client_message_id",
            name="uq_project_timeline_client_message",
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
        "ix_project_timeline_order",
        "project_timeline_entries",
        ["tenant_id", "project_id", "position"],
    )

    op.create_index(
        "ix_project_timeline_mentions",
        "project_timeline_entries",
        ["mentions"],
        postgresql_using="gin",
    )
    op.create_table(
        "project_read_states",
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.BigInteger(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.clock_timestamp(),
        ),
        sa.PrimaryKeyConstraint("tenant_id", "project_id", "user_id"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "project_id"], ["projects.tenant_id", "projects.id"], ondelete="CASCADE"
        ),
        sa.CheckConstraint("position >= 0", name="position_nonnegative"),
    )


def downgrade() -> None:
    op.drop_table("project_read_states")
    op.drop_table("project_timeline_entries")
    op.drop_constraint(op.f("ck_projects_project_version_positive"), "projects", type_="check")
    for name in ("version", "archived_by", "archived_at", "creator_id", "description"):
        op.drop_column("projects", name)
