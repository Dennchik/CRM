"""Архивирование и восстановление CRM/Tasks endpoints."""

import sqlalchemy as sa
from alembic import op

revision = "0027_entity_archive_restore"
down_revision = "0026_relationship_lifecycle"
branch_labels = None
depends_on = None

TABLES = ("companies", "contacts", "leads", "deals", "tasks")


def upgrade() -> None:
    for table in TABLES:
        op.add_column(
            table,
            sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.add_column(
            table,
            sa.Column("archived_by", sa.Uuid(), nullable=True),
        )
        op.create_foreign_key(
            f"fk_{table}_archived_by_users",
            table,
            "users",
            ["archived_by"],
            ["id"],
            ondelete="SET NULL",
        )
        op.create_index(
            f"ix_{table}_tenant_archived_at",
            table,
            ["tenant_id", "archived_at"],
        )


def downgrade() -> None:
    bind = op.get_bind()
    for table in TABLES:
        count = bind.execute(
            sa.text(f"SELECT count(*) FROM {table} WHERE archived_at IS NOT NULL")
        ).scalar_one()
        if count:
            raise RuntimeError(
                f"Нельзя откатить 0027: в таблице {table} есть архивированные объекты."
            )
    for table in reversed(TABLES):
        op.drop_index(f"ix_{table}_tenant_archived_at", table_name=table)
        op.drop_constraint(f"fk_{table}_archived_by_users", table, type_="foreignkey")
        op.drop_column(table, "archived_by")
        op.drop_column(table, "archived_at")
