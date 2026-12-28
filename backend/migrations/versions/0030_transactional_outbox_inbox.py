"""Transactional Outbox/Inbox и адресные доставки событий."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0030_transactional_outbox_inbox"
down_revision = "0029_relationship_retention"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "outbox_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("event_type", sa.String(length=160), nullable=False),
        sa.Column("schema_version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("producer", sa.String(length=64), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("correlation_id", sa.Uuid(), nullable=True),
        sa.Column("causation_id", sa.Uuid(), nullable=True),
        sa.Column(
            "payload", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("dispatched_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("schema_version > 0", name="ck_outbox_events_schema_version"),
        sa.CheckConstraint(
            "jsonb_typeof(payload) = 'object'", name="ck_outbox_events_payload_object"
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_outbox_events"),
    )
    op.create_index(
        "ix_outbox_events_pending",
        "outbox_events",
        ["created_at", "id"],
        postgresql_where=sa.text("dispatched_at IS NULL"),
    )
    op.create_index(
        "ix_outbox_events_tenant_occurred", "outbox_events", ["tenant_id", "occurred_at"]
    )

    op.create_table(
        "event_deliveries",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("consumer_code", sa.String(length=100), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="pending", nullable=False),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("replay_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "available_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("locked_by", sa.String(length=100), nullable=True),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'processing', 'delivered', 'dead')",
            name="ck_event_deliveries_status",
        ),
        sa.CheckConstraint("attempts >= 0", name="ck_event_deliveries_attempts"),
        sa.CheckConstraint("replay_count >= 0", name="ck_event_deliveries_replay_count"),
        sa.ForeignKeyConstraint(["event_id"], ["outbox_events.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_event_deliveries"),
        sa.UniqueConstraint("consumer_code", "event_id", name="uq_event_deliveries_consumer_event"),
    )
    op.create_index(
        "ix_event_deliveries_due", "event_deliveries", ["status", "available_at", "created_at"]
    )
    op.create_index("ix_event_deliveries_lease", "event_deliveries", ["status", "locked_at"])

    op.create_table(
        "event_delivery_attempts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("delivery_id", sa.Uuid(), nullable=False),
        sa.Column("attempt_no", sa.Integer(), nullable=False),
        sa.Column("replay_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("outcome", sa.String(length=20), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("error_type", sa.String(length=200), nullable=True),
        sa.CheckConstraint(
            "outcome IN ('delivered', 'duplicate', 'retry', 'dead', 'lease_expired')",
            name="ck_event_delivery_attempts_outcome",
        ),
        sa.CheckConstraint("attempt_no > 0", name="ck_event_delivery_attempts_attempt_no"),
        sa.ForeignKeyConstraint(["delivery_id"], ["event_deliveries.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_event_delivery_attempts"),
        sa.UniqueConstraint(
            "delivery_id",
            "replay_count",
            "attempt_no",
            name="uq_event_delivery_attempts_delivery_cycle_attempt",
        ),
    )
    op.create_index(
        "ix_event_delivery_attempts_finished_at",
        "event_delivery_attempts",
        ["finished_at"],
    )

    op.create_table(
        "inbox_messages",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("consumer_code", sa.String(length=100), nullable=False),
        sa.Column(
            "processed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["event_id"], ["outbox_events.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_inbox_messages"),
        sa.UniqueConstraint("consumer_code", "event_id", name="uq_inbox_messages_consumer_event"),
    )
    op.create_index("ix_inbox_messages_processed_at", "inbox_messages", ["processed_at"])


def downgrade() -> None:
    bind = op.get_bind()
    for table in ("inbox_messages", "event_delivery_attempts", "event_deliveries", "outbox_events"):
        count = bind.execute(sa.text(f"SELECT count(*) FROM {table}")).scalar_one()
        if count:
            raise RuntimeError(
                "Нельзя откатить 0030_transactional_outbox_inbox: "
                "в таблицах событий уже есть данные."
            )

    op.drop_index("ix_inbox_messages_processed_at", table_name="inbox_messages")
    op.drop_table("inbox_messages")
    op.drop_index("ix_event_delivery_attempts_finished_at", table_name="event_delivery_attempts")
    op.drop_table("event_delivery_attempts")
    op.drop_index("ix_event_deliveries_lease", table_name="event_deliveries")
    op.drop_index("ix_event_deliveries_due", table_name="event_deliveries")
    op.drop_table("event_deliveries")
    op.drop_index("ix_outbox_events_tenant_occurred", table_name="outbox_events")
    op.drop_index("ix_outbox_events_pending", table_name="outbox_events")
    op.drop_table("outbox_events")
