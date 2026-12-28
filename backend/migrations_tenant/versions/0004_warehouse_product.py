"""Warehouse product schema; requires CRM and platform.relationships.

Revision ID: warehouse_0001
Revises: crm_0001
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "warehouse_0001"
down_revision: Union[str, None] = "crm_0001"
branch_labels: Union[str, Sequence[str], None] = ("product_warehouse",)
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "warehouses",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("archived_by", sa.Uuid(), nullable=True),
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("address", sa.String(length=500), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_warehouses"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_warehouses_tenant_id_id"),
        sa.UniqueConstraint("tenant_id", "code", name="uq_warehouses_tenant_id_code"),
    )
    op.create_index("ix_warehouses_tenant_id_name", "warehouses", ["tenant_id", "name"], unique=False)

    op.create_table(
        "warehouse_products",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("archived_by", sa.Uuid(), nullable=True),
        sa.Column("sku", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("unit", sa.String(length=24), nullable=False),
        sa.Column("barcode", sa.String(length=128), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_warehouse_products"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_warehouse_products_tenant_id_id"),
        sa.UniqueConstraint("tenant_id", "sku", name="uq_warehouse_products_tenant_id_sku"),
    )
    op.create_index("ix_warehouse_products_tenant_id_name", "warehouse_products", ["tenant_id", "name"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_warehouse_products_tenant_id_name", table_name="warehouse_products")
    op.drop_table("warehouse_products")
    op.drop_index("ix_warehouses_tenant_id_name", table_name="warehouses")
    op.drop_table("warehouses")
