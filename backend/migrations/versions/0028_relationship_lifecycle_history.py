"""Публичная история lifecycle и привязка generic relation к событию."""

import sqlalchemy as sa
from alembic import op

revision = "0028_relationship_history"
down_revision = "0027_entity_archive_restore"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "relationship_lifecycle_events",
        sa.Column("relationship_id", sa.Uuid(), nullable=True),
    )
    op.create_index(
        "ix_relationship_lifecycle_events_relationship",
        "relationship_lifecycle_events",
        ["tenant_id", "relationship_id"],
    )


def downgrade() -> None:
    bind = op.get_bind()
    linked_event_count = bind.execute(
        sa.text(
            "SELECT count(*) FROM relationship_lifecycle_events WHERE relationship_id IS NOT NULL"
        )
    ).scalar_one()
    if linked_event_count:
        raise RuntimeError(
            "Нельзя откатить 0028: существуют lifecycle-события, "
            "а удаление relationship_id нарушит восстановление связей."
        )
    op.drop_index(
        "ix_relationship_lifecycle_events_relationship",
        table_name="relationship_lifecycle_events",
    )
    op.drop_column("relationship_lifecycle_events", "relationship_id")
