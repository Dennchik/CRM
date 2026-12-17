"""Контакты и связи контактов с компаниями."""

import sqlalchemy as sa
from alembic import op

revision = "0005_contacts"
down_revision = "0004_companies"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "contacts",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "tenant_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("full_name", sa.String(length=200), nullable=False),
        sa.Column("position", sa.String(length=120), nullable=True),
        sa.Column("phone", sa.String(length=40), nullable=True),
        sa.Column("email", sa.String(length=254), nullable=True),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_contacts_tenant_id_full_name", "contacts", ["tenant_id", "full_name"])
    op.create_table(
        "contact_company_links",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "tenant_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "company_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("companies.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "contact_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("contacts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("role", sa.String(length=60), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint(
            "tenant_id", "company_id", "contact_id", name="uq_contact_company_links_pair"
        ),
    )
    op.create_index(
        "ix_contact_company_links_tenant_id_contact_id",
        "contact_company_links",
        ["tenant_id", "contact_id"],
    )
    op.create_index(
        "ix_contact_company_links_tenant_id_company_id",
        "contact_company_links",
        ["tenant_id", "company_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_contact_company_links_tenant_id_company_id", table_name="contact_company_links"
    )
    op.drop_index(
        "ix_contact_company_links_tenant_id_contact_id", table_name="contact_company_links"
    )
    op.drop_table("contact_company_links")
    op.drop_index("ix_contacts_tenant_id_full_name", table_name="contacts")
    op.drop_table("contacts")
