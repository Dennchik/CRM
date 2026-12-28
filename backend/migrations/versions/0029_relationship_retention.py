"""Индексы для пакетной очистки lifecycle history и удалённых generic-связей."""

import sqlalchemy as sa
from alembic import op

revision = "0029_relationship_retention"
down_revision = "0028_relationship_history"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "ix_relationship_lifecycle_events_occurred_at",
        "relationship_lifecycle_events",
        ["occurred_at"],
    )
    op.create_index(
        "ix_product_relationships_deleted_at",
        "product_relationships",
        ["deleted_at"],
        postgresql_where=sa.text("deleted_at IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index(
        "ix_product_relationships_deleted_at",
        table_name="product_relationships",
    )
    op.drop_index(
        "ix_relationship_lifecycle_events_occurred_at",
        table_name="relationship_lifecycle_events",
    )
