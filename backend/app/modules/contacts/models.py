from uuid import UUID

from sqlalchemy import ForeignKeyConstraint, Index, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import TenantBase
from app.db.mixins import ArchivableMixin, TenantEntityMixin


class Contact(ArchivableMixin, TenantEntityMixin, TenantBase):
    __tablename__ = "contacts"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_contacts_tenant_id_id"),
        Index("ix_contacts_tenant_id_full_name", "tenant_id", "full_name"),
    )

    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    position: Mapped[str | None] = mapped_column(String(120), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(40), nullable=True)
    email: Mapped[str | None] = mapped_column(String(254), nullable=True)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)


class ContactCompanyLink(TenantEntityMixin, TenantBase):
    __tablename__ = "contact_company_links"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "company_id"],
            ["companies.tenant_id", "companies.id"],
            ondelete="CASCADE",
            name="fk_contact_company_links_company_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "contact_id"],
            ["contacts.tenant_id", "contacts.id"],
            ondelete="CASCADE",
            name="fk_contact_company_links_contact_tenant",
        ),
        UniqueConstraint(
            "tenant_id", "company_id", "contact_id", name="uq_contact_company_links_pair"
        ),
        Index("ix_contact_company_links_tenant_id_contact_id", "tenant_id", "contact_id"),
        Index("ix_contact_company_links_tenant_id_company_id", "tenant_id", "company_id"),
    )

    company_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    contact_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    role: Mapped[str | None] = mapped_column(String(60), nullable=True)
