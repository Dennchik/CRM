from sqlalchemy import Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import TenantBase
from app.db.mixins import ArchivableMixin, TenantEntityMixin


class Company(ArchivableMixin, TenantEntityMixin, TenantBase):
    __tablename__ = "companies"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_companies_tenant_id_id"),
        Index("ix_companies_tenant_id_name", "tenant_id", "name"),
    )

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    website: Mapped[str | None] = mapped_column(String(200), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(40), nullable=True)
    email: Mapped[str | None] = mapped_column(String(254), nullable=True)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
