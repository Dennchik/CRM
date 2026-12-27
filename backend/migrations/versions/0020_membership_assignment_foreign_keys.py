"""Привязка назначений сотрудников к Membership в пределах tenant."""

from alembic import op

revision = "0020_membership_fk"
down_revision = "0019_tenant_keys"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("fk_deals_owner_id_users", "deals", type_="foreignkey")
    op.drop_constraint("fk_tasks_owner_id_users", "tasks", type_="foreignkey")
    op.drop_constraint(
        "fk_deal_participants_user_id_users", "deal_participants", type_="foreignkey"
    )
    op.drop_constraint(
        "fk_task_participants_user_id_users", "task_participants", type_="foreignkey"
    )

    op.create_foreign_key(
        "fk_deals_owner_membership",
        "deals",
        "memberships",
        ["tenant_id", "owner_id"],
        ["tenant_id", "user_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_tasks_owner_membership",
        "tasks",
        "memberships",
        ["tenant_id", "owner_id"],
        ["tenant_id", "user_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_deal_participants_membership",
        "deal_participants",
        "memberships",
        ["tenant_id", "user_id"],
        ["tenant_id", "user_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_task_participants_membership",
        "task_participants",
        "memberships",
        ["tenant_id", "user_id"],
        ["tenant_id", "user_id"],
        ondelete="RESTRICT",
    )


def downgrade() -> None:
    op.drop_constraint("fk_task_participants_membership", "task_participants", type_="foreignkey")
    op.drop_constraint("fk_deal_participants_membership", "deal_participants", type_="foreignkey")
    op.drop_constraint("fk_tasks_owner_membership", "tasks", type_="foreignkey")
    op.drop_constraint("fk_deals_owner_membership", "deals", type_="foreignkey")

    op.create_foreign_key(
        "fk_deals_owner_id_users",
        "deals",
        "users",
        ["owner_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_tasks_owner_id_users",
        "tasks",
        "users",
        ["owner_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_deal_participants_user_id_users",
        "deal_participants",
        "users",
        ["user_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_foreign_key(
        "fk_task_participants_user_id_users",
        "task_participants",
        "users",
        ["user_id"],
        ["id"],
        ondelete="CASCADE",
    )
