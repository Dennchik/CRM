"""Лиды: статусы, связи с компаниями и контактами."""

import sqlalchemy as sa
from alembic import op

revision = "0006_leads"
down_revision = "0005_contacts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "leads",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "tenant_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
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
        sa.Column("source", sa.String(length=60), nullable=True),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "status IN ('new', 'in_progress', 'qualified', 'converted', 'rejected')",
            name="ck_leads_status",
        ),
    )
    op.create_index("ix_leads_tenant_id_status", "leads", ["tenant_id", "status"])
    op.create_index("ix_leads_tenant_id_title", "leads", ["tenant_id", "title"])


def downgrade() -> None:
    op.drop_index("ix_leads_tenant_id_title", table_name="leads")
    op.drop_index("ix_leads_tenant_id_status", table_name="leads")
    op.drop_table("leads")
