"""Product Registry, manifests и доступность продуктов организаций."""

from datetime import UTC, datetime
from uuid import uuid4

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0031_product_registry"
down_revision = "0030_transactional_outbox_inbox"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "tenant_product_entitlements",
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("product_code", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=16), server_default="granted", nullable=False),
        sa.Column("source", sa.String(length=40), server_default="platform", nullable=False),
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=True),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "granted_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("changed_by", sa.Uuid(), nullable=True),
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
        sa.CheckConstraint(
            "status IN ('granted', 'revoked')",
            name="ck_tenant_product_entitlements_status",
        ),
        sa.CheckConstraint(
            "length(trim(product_code)) > 0",
            name="ck_tenant_product_entitlements_product_code",
        ),
        sa.CheckConstraint(
            "valid_until IS NULL OR valid_from IS NULL OR valid_until > valid_from",
            name="ck_tenant_product_entitlements_validity",
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["changed_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("tenant_id", "product_code", name="pk_tenant_product_entitlements"),
    )
    op.create_index(
        "ix_tenant_product_entitlements_status",
        "tenant_product_entitlements",
        ["tenant_id", "status"],
    )

    op.create_table(
        "tenant_product_installations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("product_code", sa.String(length=64), nullable=False),
        sa.Column("manifest_version", sa.String(length=32), nullable=False),
        sa.Column("manifest_digest", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=16), server_default="installed", nullable=False),
        sa.Column(
            "installed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("suspended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("disabled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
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
        sa.CheckConstraint(
            "status IN ('installing', 'installed', 'active', 'suspended', 'disabling', 'disabled')",
            name="ck_tenant_product_installations_status",
        ),
        sa.CheckConstraint(
            "length(trim(product_code)) > 0",
            name="ck_tenant_product_installations_product_code",
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["updated_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name="pk_tenant_product_installations"),
        sa.UniqueConstraint(
            "tenant_id", "product_code", name="uq_tenant_product_installations_product"
        ),
    )
    op.create_index(
        "ix_tenant_product_installations_tenant_status",
        "tenant_product_installations",
        ["tenant_id", "status"],
    )

    op.create_table(
        "tenant_product_configurations",
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("product_code", sa.String(length=64), nullable=False),
        sa.Column(
            "configuration",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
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
        sa.CheckConstraint(
            "jsonb_typeof(configuration) = 'object'",
            name="ck_tenant_product_configurations_object",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "product_code"],
            ["tenant_product_installations.tenant_id", "tenant_product_installations.product_code"],
            ondelete="CASCADE",
            name="fk_tenant_product_configurations_installation",
        ),
        sa.ForeignKeyConstraint(["updated_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint(
            "tenant_id", "product_code", name="pk_tenant_product_configurations"
        ),
    )

    # Существующие организации получают те же базовые продукты, что и новые.
    # Миграция фиксирует только доступность продуктов; бизнес-данные не меняются.
    bind = op.get_bind()
    organizations = sa.table("organizations", sa.column("id", sa.Uuid()))
    tenant_ids = list(bind.execute(sa.select(organizations.c.id)).scalars())
    now = datetime.now(UTC)

    entitlement_table = sa.table(
        "tenant_product_entitlements",
        sa.column("tenant_id", sa.Uuid()),
        sa.column("product_code", sa.String(64)),
        sa.column("status", sa.String(16)),
        sa.column("source", sa.String(40)),
        sa.column("granted_at", sa.DateTime(timezone=True)),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("updated_at", sa.DateTime(timezone=True)),
    )
    installation_table = sa.table(
        "tenant_product_installations",
        sa.column("id", sa.Uuid()),
        sa.column("tenant_id", sa.Uuid()),
        sa.column("product_code", sa.String(64)),
        sa.column("manifest_version", sa.String(32)),
        sa.column("manifest_digest", sa.String(64)),
        sa.column("status", sa.String(16)),
        sa.column("installed_at", sa.DateTime(timezone=True)),
        sa.column("activated_at", sa.DateTime(timezone=True)),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("updated_at", sa.DateTime(timezone=True)),
    )
    configuration_table = sa.table(
        "tenant_product_configurations",
        sa.column("tenant_id", sa.Uuid()),
        sa.column("product_code", sa.String(64)),
        sa.column("configuration", postgresql.JSONB(astext_type=sa.Text())),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("updated_at", sa.DateTime(timezone=True)),
    )
    products = (
        (
            "crm",
            "1.0.0",
            "9ac16d529d941a8bcc5f9e11e636636a0dcac5de501c164d9d507566d577a35b",
        ),
        (
            "tasks",
            "1.0.0",
            "05bdd6f6fc2915432ef177975b78a76544a9e11c4ddb923a211f095edd84ba1f",
        ),
    )
    for tenant_id in tenant_ids:
        bind.execute(
            sa.insert(entitlement_table),
            [
                {
                    "tenant_id": tenant_id,
                    "product_code": product_code,
                    "status": "granted",
                    "source": "platform_migration",
                    "granted_at": now,
                    "created_at": now,
                    "updated_at": now,
                }
                for product_code, _, _ in products
            ],
        )
        bind.execute(
            sa.insert(installation_table),
            [
                {
                    "id": uuid4(),
                    "tenant_id": tenant_id,
                    "product_code": product_code,
                    "manifest_version": manifest_version,
                    "manifest_digest": digest,
                    "status": "active",
                    "installed_at": now,
                    "activated_at": now,
                    "created_at": now,
                    "updated_at": now,
                }
                for product_code, manifest_version, digest in products
            ],
        )
        bind.execute(
            sa.insert(configuration_table),
            [
                {
                    "tenant_id": tenant_id,
                    "product_code": product_code,
                    "configuration": {},
                    "created_at": now,
                    "updated_at": now,
                }
                for product_code, _, _ in products
            ],
        )


def downgrade() -> None:
    bind = op.get_bind()
    has_data = bind.execute(
        sa.text(
            "SELECT EXISTS (SELECT 1 FROM tenant_product_installations) "
            "OR EXISTS (SELECT 1 FROM tenant_product_entitlements) "
            "OR EXISTS (SELECT 1 FROM tenant_product_configurations)"
        )
    ).scalar()
    if has_data:
        raise RuntimeError(
            "Нельзя откатить 0031_product_registry: в реестре сохранены права, "
            "установки или конфигурации продуктов."
        )
    op.drop_table("tenant_product_configurations")
    op.drop_index(
        "ix_tenant_product_installations_tenant_status",
        table_name="tenant_product_installations",
    )
    op.drop_table("tenant_product_installations")
    op.drop_index(
        "ix_tenant_product_entitlements_status",
        table_name="tenant_product_entitlements",
    )
    op.drop_table("tenant_product_entitlements")
