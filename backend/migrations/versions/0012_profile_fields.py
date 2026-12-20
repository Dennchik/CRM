"""Личные данные пользователя и данные профиля в организации."""

import sqlalchemy as sa
from alembic import op

revision = "0012_profile_fields"
down_revision = "0011_user_presence"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for name, length in (
        ("first_name", 160),
        ("last_name", 80),
        ("middle_name", 80),
        ("gender", 40),
        ("notification_language", 80),
    ):
        op.add_column("users", sa.Column(name, sa.String(length), nullable=True))
    for name in ("job_title", "department"):
        op.add_column("memberships", sa.Column(name, sa.String(160), nullable=True))


def downgrade() -> None:
    for name in ("department", "job_title"):
        op.drop_column("memberships", name)
    for name in ("notification_language", "gender", "middle_name", "last_name", "first_name"):
        op.drop_column("users", name)
