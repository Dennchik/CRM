"""Сделки и воронки продаж: воронки, этапы с исходом, сделки со статусом."""

import sqlalchemy as sa
from alembic import op

revision = "0007_deals"
down_revision = "0006_leads"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "pipelines",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "tenant_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_pipelines_tenant_id_name", "pipelines", ["tenant_id", "name"])

    op.create_table(
        "pipeline_stages",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "tenant_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "pipeline_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("pipelines.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("outcome", sa.String(length=10), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "outcome IS NULL OR outcome IN ('won', 'lost')",
            name="ck_pipeline_stages_outcome",
        ),
    )
    op.create_index(
        "ix_pipeline_stages_tenant_id_pipeline", "pipeline_stages", ["tenant_id", "pipeline_id"]
    )

    op.create_table(
        "deals",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "tenant_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column(
            "stage_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("pipeline_stages.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("amount", sa.Numeric(14, 2), nullable=True),
        sa.Column("expected_close_date", sa.Date(), nullable=True),
        sa.Column(
            "company_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("companies.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "contact_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("contacts.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "lead_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("leads.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("status IN ('open', 'won', 'lost')", name="ck_deals_status"),
    )
    op.create_index("ix_deals_tenant_id_status", "deals", ["tenant_id", "status"])
    op.create_index("ix_deals_tenant_id_stage_id", "deals", ["tenant_id", "stage_id"])
    op.create_index("ix_deals_tenant_id_title", "deals", ["tenant_id", "title"])

    # Существующие организации получают воронку по умолчанию; новые создаются
    # в сервисе регистрации (app.modules.deals.service.seed_default_pipeline).
    conn = op.get_bind()
    conn.execute(
        sa.text(
            "INSERT INTO pipelines (id, tenant_id, name, created_at, updated_at) "
            "SELECT gen_random_uuid(), id, 'Воронка продаж', now(), now() FROM organizations"
        )
    )
    conn.execute(
        sa.text(
            "INSERT INTO pipeline_stages "
            "(id, tenant_id, pipeline_id, name, position, outcome, created_at, updated_at) "
            "SELECT gen_random_uuid(), p.tenant_id, p.id, s.name, s.position, s.outcome, "
            "now(), now() "
            "FROM pipelines p CROSS JOIN (VALUES "
            "('Новый', 1, NULL::varchar), "
            "('В работе', 2, NULL::varchar), "
            "('Предложение', 3, NULL::varchar), "
            "('Переговоры', 4, NULL::varchar), "
            "('Выиграна', 5, 'won'), "
            "('Проиграна', 6, 'lost')"
            ") AS s(name, position, outcome)"
        )
    )


def downgrade() -> None:
    op.drop_index("ix_deals_tenant_id_title", table_name="deals")
    op.drop_index("ix_deals_tenant_id_stage_id", table_name="deals")
    op.drop_index("ix_deals_tenant_id_status", table_name="deals")
    op.drop_table("deals")
    op.drop_index("ix_pipeline_stages_tenant_id_pipeline", table_name="pipeline_stages")
    op.drop_table("pipeline_stages")
    op.drop_index("ix_pipelines_tenant_id_name", table_name="pipelines")
    op.drop_table("pipelines")
