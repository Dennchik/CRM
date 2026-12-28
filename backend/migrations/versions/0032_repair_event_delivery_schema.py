"""Восстановление отсутствующих объектов схемы Event Delivery.

Ревизия 0030 могла быть отмечена применённой на базах, где её DDL был неполным.
Изменение идемпотентно сверяет физическую схему с контрактом моделей.
"""

import sqlalchemy as sa
from alembic import op

revision = "0032_event_schema_repair"
down_revision = "0031_product_registry"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if "event_deliveries" not in tables:
        raise RuntimeError(
            "Нельзя восстановить Event Delivery: отсутствует таблица event_deliveries."
        )

    delivery_columns = {column["name"] for column in inspector.get_columns("event_deliveries")}
    if "replay_count" not in delivery_columns:
        op.add_column(
            "event_deliveries",
            sa.Column("replay_count", sa.Integer(), server_default="0", nullable=False),
        )

    if "event_delivery_attempts" not in tables:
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


def downgrade() -> None:
    # Ремонт схемы намеренно сохраняется при откате к 0031:
    # миграция 0030 ожидает все эти объекты и проверяет их наличие перед downgrade.
    pass
