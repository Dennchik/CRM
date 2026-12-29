"""Enforce organization-scoped Membership lifecycle invariants.

Revision ID: core_0004
Revises: core_0003
Create Date: 2026-12-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "core_0004"
down_revision: str | None = "core_0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint(
        "fk_memberships_tenant_id_organizations", "memberships", type_="foreignkey"
    )
    op.drop_constraint("fk_memberships_user_id_users", "memberships", type_="foreignkey")
    op.create_foreign_key(
        "fk_memberships_tenant_id_organizations",
        "memberships",
        "organizations",
        ["tenant_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_memberships_user_id_users",
        "memberships",
        "users",
        ["user_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_check_constraint(
        "ck_memberships_role_code",
        "memberships",
        "role_code IN ('owner', 'admin', 'member')",
    )
    op.create_check_constraint(
        "ck_memberships_owner_active",
        "memberships",
        "role_code <> 'owner' OR is_active IS TRUE",
    )
    op.create_index(
        "uq_memberships_active_owner_per_tenant",
        "memberships",
        ["tenant_id"],
        unique=True,
        postgresql_where=sa.text("role_code = 'owner' AND is_active IS TRUE"),
    )


def downgrade() -> None:
    op.drop_index("uq_memberships_active_owner_per_tenant", table_name="memberships")
    op.drop_constraint("ck_memberships_owner_active", "memberships", type_="check")
    op.drop_constraint("ck_memberships_role_code", "memberships", type_="check")
    op.drop_constraint("fk_memberships_user_id_users", "memberships", type_="foreignkey")
    op.drop_constraint(
        "fk_memberships_tenant_id_organizations", "memberships", type_="foreignkey"
    )
    op.create_foreign_key(
        "fk_memberships_tenant_id_organizations",
        "memberships",
        "organizations",
        ["tenant_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_foreign_key(
        "fk_memberships_user_id_users",
        "memberships",
        "users",
        ["user_id"],
        ["id"],
        ondelete="CASCADE",
    )
