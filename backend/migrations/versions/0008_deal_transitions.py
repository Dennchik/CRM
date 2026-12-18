"""История переходов сделок: снимки этапов и автора перехода."""

import sqlalchemy as sa
from alembic import op

revision = "0008_deal_transitions"
down_revision = "0007_deals"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "deal_transitions",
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
            "from_stage_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("pipeline_stages.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "to_stage_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("pipeline_stages.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("from_stage_name", sa.String(length=100), nullable=True),
        sa.Column("to_stage_name", sa.String(length=100), nullable=False),
        sa.Column("to_status", sa.String(length=10), nullable=False),
        sa.Column(
            "actor_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("actor_name", sa.String(length=200), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "to_status IN ('open', 'won', 'lost')",
            name="ck_deal_transitions_to_status",
        ),
    )
    op.create_index(
        "ix_deal_transitions_tenant_id_deal", "deal_transitions", ["tenant_id", "deal_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_deal_transitions_tenant_id_deal", table_name="deal_transitions")
    op.drop_table("deal_transitions")
