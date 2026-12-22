"""Ключ фотографии профиля в объектном хранилище."""

import sqlalchemy as sa
from alembic import op

revision = "0013_user_avatar"
down_revision = "0012_profile_fields"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("avatar_key", sa.String(160), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "avatar_key")
