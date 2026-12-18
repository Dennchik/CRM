"""Ответственный сделки и участники: наблюдатели и участники работ."""

import sqlalchemy as sa
from alembic import op

revision = "0009_deal_participants"
down_revision = "0008_deal_transitions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "deals",
        sa.Column(
            "owner_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_table(
        "deal_participants",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "tenant_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "deal_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("deals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("role IN ('participant', 'observer')", name="ck_deal_participants_role"),
        sa.UniqueConstraint(
            "tenant_id", "deal_id", "user_id", name="uq_deal_participants_tenant_deal_user"
        ),
    )
    op.create_index(
        "ix_deal_participants_tenant_id_deal", "deal_participants", ["tenant_id", "deal_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_deal_participants_tenant_id_deal", table_name="deal_participants")
    op.drop_table("deal_participants")
    op.drop_column("deals", "owner_id")
