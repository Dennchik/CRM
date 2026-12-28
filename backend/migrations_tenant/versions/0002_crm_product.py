"""CRM product schema.

Revision ID: crm_0001
Revises: tenant_0001
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "crm_0001"
down_revision: Union[str, None] = "tenant_0001"
branch_labels: Union[str, Sequence[str], None] = ("product_crm",)
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "companies",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("archived_by", sa.Uuid(), nullable=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("website", sa.String(length=200), nullable=True),
        sa.Column("phone", sa.String(length=40), nullable=True),
        sa.Column("email", sa.String(length=254), nullable=True),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_companies"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_companies_tenant_id_id"),
    )
    op.create_index("ix_companies_tenant_id_name", "companies", ["tenant_id", "name"], unique=False)

    op.create_table(
        "contacts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("archived_by", sa.Uuid(), nullable=True),
        sa.Column("full_name", sa.String(length=200), nullable=False),
        sa.Column("position", sa.String(length=120), nullable=True),
        sa.Column("phone", sa.String(length=40), nullable=True),
        sa.Column("email", sa.String(length=254), nullable=True),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_contacts"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_contacts_tenant_id_id"),
    )
    op.create_index("ix_contacts_tenant_id_full_name", "contacts", ["tenant_id", "full_name"], unique=False)

    op.create_table(
        "pipelines", sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_pipelines"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_pipelines_tenant_id_id"),
    )
    op.create_index("ix_pipelines_tenant_id_name", "pipelines", ["tenant_id", "name"], unique=False)

    op.create_table(
        "leads",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("archived_by", sa.Uuid(), nullable=True),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("company_id", sa.Uuid(), nullable=True),
        sa.Column("contact_id", sa.Uuid(), nullable=True),
        sa.Column("source", sa.String(length=60), nullable=True),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.CheckConstraint("status IN ('new', 'in_progress', 'qualified', 'converted', 'rejected')", name="ck_leads_ck_leads_status"),
        sa.ForeignKeyConstraint(["tenant_id", "company_id"], ["companies.tenant_id", "companies.id"], name="fk_leads_company_tenant", ondelete="SET NULL (company_id)"),
        sa.ForeignKeyConstraint(["tenant_id", "contact_id"], ["contacts.tenant_id", "contacts.id"], name="fk_leads_contact_tenant", ondelete="SET NULL (contact_id)"),
        sa.PrimaryKeyConstraint("id", name="pk_leads"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_leads_tenant_id_id"),
    )
    op.create_index("ix_leads_tenant_id_status", "leads", ["tenant_id", "status"], unique=False)
    op.create_index("ix_leads_tenant_id_title", "leads", ["tenant_id", "title"], unique=False)

    op.create_table(
        "pipeline_stages", sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("pipeline_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("outcome", sa.String(length=10), nullable=True),
        sa.CheckConstraint("outcome IS NULL OR outcome IN ('won', 'lost')", name="ck_pipeline_stages_ck_pipeline_stages_outcome"),
        sa.ForeignKeyConstraint(["tenant_id", "pipeline_id"], ["pipelines.tenant_id", "pipelines.id"], name="fk_pipeline_stages_pipeline_tenant", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_pipeline_stages"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_pipeline_stages_tenant_id_id"),
    )
    op.create_index("ix_pipeline_stages_tenant_id_pipeline", "pipeline_stages", ["tenant_id", "pipeline_id"], unique=False)

    op.create_table(
        "deals",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("archived_by", sa.Uuid(), nullable=True),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("stage_id", sa.Uuid(), nullable=False),
        sa.Column("amount", sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column("expected_close_date", sa.Date(), nullable=True),
        sa.Column("company_id", sa.Uuid(), nullable=True),
        sa.Column("contact_id", sa.Uuid(), nullable=True),
        sa.Column("lead_id", sa.Uuid(), nullable=True),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("owner_id", sa.Uuid(), nullable=True),
        sa.CheckConstraint("status IN ('open', 'won', 'lost')", name="ck_deals_ck_deals_status"),
        sa.ForeignKeyConstraint(["tenant_id", "stage_id"], ["pipeline_stages.tenant_id", "pipeline_stages.id"], name="fk_deals_stage_tenant", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["tenant_id", "company_id"], ["companies.tenant_id", "companies.id"], name="fk_deals_company_tenant", ondelete="SET NULL (company_id)"),
        sa.ForeignKeyConstraint(["tenant_id", "contact_id"], ["contacts.tenant_id", "contacts.id"], name="fk_deals_contact_tenant", ondelete="SET NULL (contact_id)"),
        sa.ForeignKeyConstraint(["tenant_id", "lead_id"], ["leads.tenant_id", "leads.id"], name="fk_deals_lead_tenant", ondelete="SET NULL (lead_id)"),
        sa.PrimaryKeyConstraint("id", name="pk_deals"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_deals_tenant_id_id"),
    )
    op.create_index("ix_deals_tenant_id_status", "deals", ["tenant_id", "status"], unique=False)
    op.create_index("ix_deals_tenant_id_stage_id", "deals", ["tenant_id", "stage_id"], unique=False)
    op.create_index("ix_deals_tenant_id_title", "deals", ["tenant_id", "title"], unique=False)

    op.create_table(
        "deal_participants", sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deal_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.CheckConstraint("role IN ('participant', 'observer')", name="ck_deal_participants_ck_deal_participants_role"),
        sa.ForeignKeyConstraint(["tenant_id", "deal_id"], ["deals.tenant_id", "deals.id"], name="fk_deal_participants_deal_tenant", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_deal_participants"),
        sa.UniqueConstraint("tenant_id", "deal_id", "user_id", name="uq_deal_participants_tenant_deal_user"),
    )
    op.create_index("ix_deal_participants_tenant_id_deal", "deal_participants", ["tenant_id", "deal_id"], unique=False)

    op.create_table(
        "deal_transitions", sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deal_id", sa.Uuid(), nullable=False),
        sa.Column("from_stage_id", sa.Uuid(), nullable=True),
        sa.Column("to_stage_id", sa.Uuid(), nullable=True),
        sa.Column("from_stage_name", sa.String(length=100), nullable=True),
        sa.Column("to_stage_name", sa.String(length=100), nullable=False),
        sa.Column("to_status", sa.String(length=10), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=True),
        sa.Column("actor_name", sa.String(length=200), nullable=True),
        sa.CheckConstraint("to_status IN ('open', 'won', 'lost')", name="ck_deal_transitions_ck_deal_transitions_to_status"),
        sa.ForeignKeyConstraint(["tenant_id", "deal_id"], ["deals.tenant_id", "deals.id"], name="fk_deal_transitions_deal_tenant", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tenant_id", "from_stage_id"], ["pipeline_stages.tenant_id", "pipeline_stages.id"], name="fk_deal_transitions_from_stage_tenant", ondelete="SET NULL (from_stage_id)"),
        sa.ForeignKeyConstraint(["tenant_id", "to_stage_id"], ["pipeline_stages.tenant_id", "pipeline_stages.id"], name="fk_deal_transitions_to_stage_tenant", ondelete="SET NULL (to_stage_id)"),
        sa.PrimaryKeyConstraint("id", name="pk_deal_transitions"),
    )
    op.create_index("ix_deal_transitions_tenant_id_deal", "deal_transitions", ["tenant_id", "deal_id"], unique=False)

    op.create_table(
        "contact_company_links", sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("company_id", sa.Uuid(), nullable=False),
        sa.Column("contact_id", sa.Uuid(), nullable=False),
        sa.Column("role", sa.String(length=60), nullable=True),
        sa.ForeignKeyConstraint(["tenant_id", "company_id"], ["companies.tenant_id", "companies.id"], name="fk_contact_company_links_company_tenant", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tenant_id", "contact_id"], ["contacts.tenant_id", "contacts.id"], name="fk_contact_company_links_contact_tenant", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_contact_company_links"),
        sa.UniqueConstraint("tenant_id", "company_id", "contact_id", name="uq_contact_company_links_pair"),
    )
    op.create_index("ix_contact_company_links_tenant_id_contact_id", "contact_company_links", ["tenant_id", "contact_id"], unique=False)
    op.create_index("ix_contact_company_links_tenant_id_company_id", "contact_company_links", ["tenant_id", "company_id"], unique=False)

    op.create_table(
        "activities", sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("happened_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("author_id", sa.Uuid(), nullable=True),
        sa.Column("author_name", sa.String(length=200), nullable=True),
        sa.Column("deal_id", sa.Uuid(), nullable=True),
        sa.Column("company_id", sa.Uuid(), nullable=True),
        sa.Column("contact_id", sa.Uuid(), nullable=True),
        sa.Column("lead_id", sa.Uuid(), nullable=True),
        sa.Column("deal_title_snapshot", sa.String(length=500), nullable=True),
        sa.Column("company_name_snapshot", sa.String(length=500), nullable=True),
        sa.Column("contact_name_snapshot", sa.String(length=500), nullable=True),
        sa.Column("lead_title_snapshot", sa.String(length=500), nullable=True),
        sa.CheckConstraint("kind IN ('call', 'email', 'meeting', 'note', 'other')", name="ck_activities_ck_activities_kind"),
        sa.ForeignKeyConstraint(["tenant_id", "deal_id"], ["deals.tenant_id", "deals.id"], name="fk_activities_deal_tenant", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["tenant_id", "company_id"], ["companies.tenant_id", "companies.id"], name="fk_activities_company_tenant", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["tenant_id", "contact_id"], ["contacts.tenant_id", "contacts.id"], name="fk_activities_contact_tenant", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["tenant_id", "lead_id"], ["leads.tenant_id", "leads.id"], name="fk_activities_lead_tenant", ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name="pk_activities"),
    )
    op.create_index("ix_activities_tenant_id_happened_at", "activities", ["tenant_id", "happened_at"], unique=False)
    op.create_index("ix_activities_tenant_id_deal_id", "activities", ["tenant_id", "deal_id"], unique=False)

    op.create_table(
        "comments", sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("author_id", sa.Uuid(), nullable=True),
        sa.Column("author_name", sa.String(length=200), nullable=True),
        sa.Column("deal_id", sa.Uuid(), nullable=True),
        sa.Column("company_id", sa.Uuid(), nullable=True),
        sa.Column("contact_id", sa.Uuid(), nullable=True),
        sa.Column("lead_id", sa.Uuid(), nullable=True),
        sa.Column("target_type", sa.String(length=20), nullable=True),
        sa.Column("target_name", sa.String(length=500), nullable=True),
        sa.CheckConstraint(
            "(((deal_id IS NOT NULL)::int + (company_id IS NOT NULL)::int + (contact_id IS NOT NULL)::int + (lead_id IS NOT NULL)::int = 1 AND target_type IS NULL AND target_name IS NULL) OR ((deal_id IS NULL)::int + (company_id IS NULL)::int + (contact_id IS NULL)::int + (lead_id IS NULL)::int = 4 AND target_type IN ('deal', 'company', 'contact', 'lead') AND target_name IS NOT NULL))",
            name="ck_comments_ck_comments_single_target_or_snapshot",
        ),
        sa.ForeignKeyConstraint(["tenant_id", "deal_id"], ["deals.tenant_id", "deals.id"], name="fk_comments_deal_tenant", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["tenant_id", "company_id"], ["companies.tenant_id", "companies.id"], name="fk_comments_company_tenant", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["tenant_id", "contact_id"], ["contacts.tenant_id", "contacts.id"], name="fk_comments_contact_tenant", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["tenant_id", "lead_id"], ["leads.tenant_id", "leads.id"], name="fk_comments_lead_tenant", ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name="pk_comments"),
    )
    op.create_index("ix_comments_tenant_id_deal_id", "comments", ["tenant_id", "deal_id"], unique=False)
    op.create_index("ix_comments_tenant_id_company_id", "comments", ["tenant_id", "company_id"], unique=False)
    op.create_index("ix_comments_tenant_id_contact_id", "comments", ["tenant_id", "contact_id"], unique=False)
    op.create_index("ix_comments_tenant_id_lead_id", "comments", ["tenant_id", "lead_id"], unique=False)


def downgrade() -> None:
    for index in (
        "ix_comments_tenant_id_lead_id", "ix_comments_tenant_id_contact_id",
        "ix_comments_tenant_id_company_id", "ix_comments_tenant_id_deal_id",
    ):
        op.drop_index(index, table_name="comments")
    op.drop_table("comments")
    op.drop_index("ix_activities_tenant_id_deal_id", table_name="activities")
    op.drop_index("ix_activities_tenant_id_happened_at", table_name="activities")
    op.drop_table("activities")
    op.drop_index("ix_contact_company_links_tenant_id_company_id", table_name="contact_company_links")
    op.drop_index("ix_contact_company_links_tenant_id_contact_id", table_name="contact_company_links")
    op.drop_table("contact_company_links")
    op.drop_index("ix_deal_transitions_tenant_id_deal", table_name="deal_transitions")
    op.drop_table("deal_transitions")
    op.drop_index("ix_deal_participants_tenant_id_deal", table_name="deal_participants")
    op.drop_table("deal_participants")
    for index in ("ix_deals_tenant_id_title", "ix_deals_tenant_id_stage_id", "ix_deals_tenant_id_status"):
        op.drop_index(index, table_name="deals")
    op.drop_table("deals")
    op.drop_index("ix_pipeline_stages_tenant_id_pipeline", table_name="pipeline_stages")
    op.drop_table("pipeline_stages")
    op.drop_index("ix_leads_tenant_id_title", table_name="leads")
    op.drop_index("ix_leads_tenant_id_status", table_name="leads")
    op.drop_table("leads")
    op.drop_index("ix_pipelines_tenant_id_name", table_name="pipelines")
    op.drop_table("pipelines")
    op.drop_index("ix_contacts_tenant_id_full_name", table_name="contacts")
    op.drop_table("contacts")
    op.drop_index("ix_companies_tenant_id_name", table_name="companies")
    op.drop_table("companies")
