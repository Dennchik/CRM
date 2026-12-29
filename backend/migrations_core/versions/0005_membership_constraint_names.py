"""Normalize Membership check-constraint names to ORM metadata.

Revision ID: core_0005
Revises: core_0004
Create Date: 2026-12-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "core_0005"
down_revision: str | None = "core_0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_CONSTRAINTS = (
    (
        "ck_memberships_ck_memberships_role_code",
        "ck_memberships_role_code",
        "role_code IN ('owner', 'admin', 'member')",
    ),
    (
        "ck_memberships_ck_memberships_owner_active",
        "ck_memberships_owner_active",
        "role_code <> 'owner' OR is_active IS TRUE",
    ),
)


def upgrade() -> None:
    existing = {
        item["name"] for item in sa.inspect(op.get_bind()).get_check_constraints("memberships")
    }
    for old_name, new_name, expression in _CONSTRAINTS:
        if old_name in existing:
            op.drop_constraint(op.f(old_name), "memberships", type_="check")
        if new_name not in existing:
            op.create_check_constraint(op.f(new_name), "memberships", expression)


def downgrade() -> None:
    existing = {
        item["name"] for item in sa.inspect(op.get_bind()).get_check_constraints("memberships")
    }
    for old_name, new_name, expression in _CONSTRAINTS:
        if new_name in existing:
            op.drop_constraint(op.f(new_name), "memberships", type_="check")
        if old_name not in existing:
            op.create_check_constraint(op.f(old_name), "memberships", expression)
