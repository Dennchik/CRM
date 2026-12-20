"""Метка последнего сигнала присутствия пользователя."""

import sqlalchemy as sa
from alembic import op

revision = "0011_user_presence"
down_revision = "0010_tasks_activities"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "last_seen_at")
