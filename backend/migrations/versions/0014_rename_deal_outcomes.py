"""Переименовать итоговые этапы стандартных воронок продаж."""

import sqlalchemy as sa
from alembic import op

revision = "0014_rename_deal_outcomes"
down_revision = "0013_user_avatar"
branch_labels = None
depends_on = None


def _rename_stages(old_name: str, new_name: str, outcome: str) -> None:
    pipelines = sa.table("pipelines", sa.column("id", sa.Uuid()), sa.column("name", sa.String()))
    stages = sa.table(
        "pipeline_stages",
        sa.column("pipeline_id", sa.Uuid()),
        sa.column("name", sa.String()),
        sa.column("outcome", sa.String()),
    )
    standard_pipelines = sa.select(pipelines.c.id).where(pipelines.c.name == "Воронка продаж")
    op.execute(
        sa.update(stages)
        .where(
            stages.c.pipeline_id.in_(standard_pipelines),
            stages.c.name == old_name,
            stages.c.outcome == outcome,
        )
        .values(name=new_name)
    )


def upgrade() -> None:
    _rename_stages("Выиграна", "Закрыта успешно", "won")
    _rename_stages("Проиграна", "Закрыта без сделки", "lost")


def downgrade() -> None:
    _rename_stages("Закрыта успешно", "Выиграна", "won")
    _rename_stages("Закрыта без сделки", "Проиграна", "lost")
