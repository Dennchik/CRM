"""История lifecycle межпродуктовых отношений."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0026_relationship_lifecycle"
down_revision = "0025_typed_relationship_policies"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "relationship_lifecycle_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("operation_id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("relation_code", sa.String(length=100), nullable=False),
        sa.Column("definition_version", sa.Integer(), nullable=False),
        sa.Column("source_product", sa.String(length=64), nullable=False),
        sa.Column("source_type", sa.String(length=64), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("target_product", sa.String(length=64), nullable=False),
        sa.Column("target_type", sa.String(length=64), nullable=False),
        sa.Column("target_id", sa.Uuid(), nullable=False),
        sa.Column("endpoint_side", sa.String(length=6), nullable=False),
        sa.Column("policy", sa.String(length=24), nullable=False),
        sa.Column("snapshot_schema_version", sa.Integer(), nullable=False),
        sa.Column("endpoint_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("reason", sa.String(length=80), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=True),
        sa.Column(
            "occurred_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "endpoint_side IN ('source', 'target')",
            name="ck_relationship_lifecycle_events_endpoint_side",
        ),
        sa.CheckConstraint(
            "policy IN ('restrict', 'preserve_tombstone', 'detach')",
            name="ck_relationship_lifecycle_events_policy",
        ),
        sa.CheckConstraint(
            "snapshot_schema_version > 0",
            name="ck_relationship_lifecycle_events_snapshot_version",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(endpoint_snapshot) = 'object'",
            name="ck_relationship_lifecycle_events_snapshot_object",
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["actor_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_relationship_lifecycle_events_source",
        "relationship_lifecycle_events",
        ["tenant_id", "source_product", "source_type", "source_id"],
    )
    op.create_index(
        "ix_relationship_lifecycle_events_target",
        "relationship_lifecycle_events",
        ["tenant_id", "target_product", "target_type", "target_id"],
    )


def downgrade() -> None:
    bind = op.get_bind()
    event_count = bind.execute(
        sa.text("SELECT count(*) FROM relationship_lifecycle_events")
    ).scalar_one()
    if event_count:
        raise RuntimeError(
            "Нельзя откатить 0026: существуют исторические lifecycle-события отношений."
        )
    op.drop_index(
        "ix_relationship_lifecycle_events_target", table_name="relationship_lifecycle_events"
    )
    op.drop_index(
        "ix_relationship_lifecycle_events_source", table_name="relationship_lifecycle_events"
    )
    op.drop_table("relationship_lifecycle_events")
