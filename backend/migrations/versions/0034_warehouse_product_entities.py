"""Add persistent warehouse and product entities for the WMS product."""

import sqlalchemy as sa
from alembic import op

revision = "0034_warehouse_product_entities"
down_revision = "0033_legacy_product_bootstrap"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "warehouses",
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("address", sa.String(length=500), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("archived_by", sa.Uuid(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["archived_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["tenant_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_warehouses")),
        sa.UniqueConstraint("tenant_id", "code", name="uq_warehouses_tenant_id_code"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_warehouses_tenant_id_id"),
    )
    op.create_index(
        "ix_warehouses_tenant_id_name", "warehouses", ["tenant_id", "name"], unique=False
    )
    op.create_table(
        "warehouse_products",
        sa.Column("sku", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("unit", sa.String(length=24), nullable=False),
        sa.Column("barcode", sa.String(length=128), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("archived_by", sa.Uuid(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["archived_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["tenant_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_warehouse_products")),
        sa.UniqueConstraint("tenant_id", "sku", name="uq_warehouse_products_tenant_id_sku"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_warehouse_products_tenant_id_id"),
    )
    op.create_index(
        "ix_warehouse_products_tenant_id_name",
        "warehouse_products",
        ["tenant_id", "name"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_warehouse_products_tenant_id_name", table_name="warehouse_products")
    op.drop_table("warehouse_products")
    op.drop_index("ix_warehouses_tenant_id_name", table_name="warehouses")
    op.drop_table("warehouses")
