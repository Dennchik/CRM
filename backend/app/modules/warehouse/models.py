from uuid import UUID

from sqlalchemy import ForeignKeyConstraint, Index, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import TenantBase
from app.db.mixins import ArchivableMixin, TenantEntityMixin


class Warehouse(ArchivableMixin, TenantEntityMixin, TenantBase):
    __tablename__ = "warehouses"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_warehouses_tenant_id_id"),
        UniqueConstraint("tenant_id", "code", name="uq_warehouses_tenant_id_code"),
        Index("ix_warehouses_tenant_id_name", "tenant_id", "name"),
    )
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    address: Mapped[str | None] = mapped_column(String(500), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)


class WarehouseProduct(ArchivableMixin, TenantEntityMixin, TenantBase):
    __tablename__ = "warehouse_products"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_warehouse_products_tenant_id_id"),
        ForeignKeyConstraint(
            ["tenant_id", "unit_id"],
            ["warehouse_units.tenant_id", "warehouse_units.id"],
            name="fk_warehouse_product_unit",
        ),
        UniqueConstraint("tenant_id", "sku", name="uq_warehouse_products_tenant_id_sku"),
        Index("ix_warehouse_products_tenant_id_name", "tenant_id", "name"),
    )
    sku: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    unit: Mapped[str] = mapped_column(String(24), nullable=False, default="шт.")
    unit_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    barcode: Mapped[str | None] = mapped_column(String(128), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
