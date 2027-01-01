"""Именованные личные и общие представления списков."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "core_0008"
down_revision = "core_0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "saved_list_views",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("resource", sa.String(80), nullable=False),
        sa.Column("scope", sa.String(10), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("name_key", sa.String(240), nullable=False),
        sa.Column("configuration", postgresql.JSONB(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "owner_id"],
            ["memberships.tenant_id", "memberships.user_id"],
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("scope IN ('personal', 'shared')", name="scope_valid"),
        sa.CheckConstraint("version > 0", name="version_positive"),
    )
    op.create_index(
        "uq_saved_list_views_personal",
        "saved_list_views",
        ["tenant_id", "resource", "owner_id", "name_key"],
        unique=True,
        postgresql_where=sa.text("scope = 'personal'"),
    )
    op.create_index(
        "uq_saved_list_views_shared",
        "saved_list_views",
        ["tenant_id", "resource", "name_key"],
        unique=True,
        postgresql_where=sa.text("scope = 'shared'"),
    )


def downgrade() -> None:
    # Откат не должен незаметно уничтожать сохранённые настройки сотрудников.
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM saved_list_views) THEN
            RAISE EXCEPTION 'Сохранённые представления существуют; откат запрещён';
        END IF;
    END $$""")
    op.drop_table("saved_list_views")
