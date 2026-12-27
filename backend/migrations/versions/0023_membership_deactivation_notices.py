"""Уведомления о сохранённых назначениях деактивированных участников."""

import sqlalchemy as sa
from alembic import op

revision = "0023_membership_notices"
down_revision = "0022_history_snapshots"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "membership_deactivation_notices",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("membership_user_id", sa.Uuid(), nullable=False),
        sa.Column("member_name", sa.String(length=160), nullable=False),
        sa.Column("status", sa.String(length=20), server_default=sa.text("'open'"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["tenant_id", "membership_user_id"],
            ["memberships.tenant_id", "memberships.user_id"],
            name="fk_membership_deactivation_notice_membership",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "tenant_id",
            "membership_user_id",
            name="uq_membership_deactivation_notice_membership",
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_membership_deactivation_notice_tenant_id"),
        sa.CheckConstraint(
            "status IN ('open', 'resolved')", name="ck_membership_deactivation_notice_status"
        ),
    )
    op.create_index(
        "ix_membership_deactivation_notices_tenant_status",
        "membership_deactivation_notices",
        ["tenant_id", "status"],
    )
    op.create_table(
        "membership_deactivation_assignments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("notice_id", sa.Uuid(), nullable=False),
        sa.Column("assignment_type", sa.String(length=32), nullable=False),
        sa.Column("entity_id", sa.Uuid(), nullable=False),
        sa.Column("assigned_user_id", sa.Uuid(), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=True),
        sa.Column("entity_title", sa.String(length=500), nullable=False),
        sa.Column("is_processed", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("new_assignee_id", sa.Uuid(), nullable=True),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["tenant_id", "notice_id"],
            ["membership_deactivation_notices.tenant_id", "membership_deactivation_notices.id"],
            name="fk_membership_deactivation_assignment_notice",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "notice_id",
            "assignment_type",
            "entity_id",
            "role",
            name="uq_membership_deactivation_assignment",
        ),
        sa.CheckConstraint(
            (
                "assignment_type IN ('deal_owner', 'deal_participant', "
                "'task_owner', 'task_participant')"
            ),
            name="ck_membership_deactivation_assignment_type",
        ),
    )
    op.create_index(
        "ix_membership_deactivation_assignments_notice",
        "membership_deactivation_assignments",
        ["tenant_id", "notice_id"],
    )


def downgrade() -> None:
    bind = op.get_bind()
    notice_count = bind.execute(
        sa.text("SELECT count(*) FROM membership_deactivation_notices")
    ).scalar_one()
    if notice_count:
        raise RuntimeError(
            "Нельзя откатить 0023: существуют уведомления о деактивации "
            "и история обработки назначений."
        )

    op.drop_index(
        "ix_membership_deactivation_assignments_notice",
        table_name="membership_deactivation_assignments",
    )
    op.drop_table("membership_deactivation_assignments")
    op.drop_index(
        "ix_membership_deactivation_notices_tenant_status",
        table_name="membership_deactivation_notices",
    )
    op.drop_table("membership_deactivation_notices")
