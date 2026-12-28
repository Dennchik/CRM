"""Backfill default CRM and Tasks products for legacy organizations."""

from uuid import uuid4

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0033_legacy_product_bootstrap"
down_revision = "0032_event_schema_repair"
branch_labels = None
depends_on = None

_PRODUCTS = (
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


def upgrade() -> None:
    bind = op.get_bind()
    organizations = sa.table("organizations", sa.column("id", sa.Uuid()))
    tenant_ids = list(bind.execute(sa.select(organizations.c.id)).scalars())
    if not tenant_ids:
        return

    now = sa.func.now()
    entitlements = sa.table(
        "tenant_product_entitlements",
        sa.column("tenant_id", sa.Uuid()),
        sa.column("product_code", sa.String(64)),
        sa.column("status", sa.String(16)),
        sa.column("source", sa.String(40)),
        sa.column("granted_at", sa.DateTime(timezone=True)),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("updated_at", sa.DateTime(timezone=True)),
    )
    installations = sa.table(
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
    configurations = sa.table(
        "tenant_product_configurations",
        sa.column("tenant_id", sa.Uuid()),
        sa.column("product_code", sa.String(64)),
        sa.column("configuration", postgresql.JSONB()),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("updated_at", sa.DateTime(timezone=True)),
    )

    for product_code, _, _ in _PRODUCTS:
        bind.execute(
            postgresql.insert(entitlements)
            .values(
                [
                    {
                        "tenant_id": tenant_id,
                        "product_code": product_code,
                        "status": "granted",
                        "source": "platform_legacy_bootstrap",
                        "granted_at": now,
                        "created_at": now,
                        "updated_at": now,
                    }
                    for tenant_id in tenant_ids
                ]
            )
            .on_conflict_do_nothing(index_elements=["tenant_id", "product_code"])
        )

    for product_code, version, digest in _PRODUCTS:
        bind.execute(
            postgresql.insert(installations)
            .values(
                [
                    {
                        "id": uuid4(),
                        "tenant_id": tenant_id,
                        "product_code": product_code,
                        "manifest_version": version,
                        "manifest_digest": digest,
                        "status": "active",
                        "installed_at": now,
                        "activated_at": now,
                        "created_at": now,
                        "updated_at": now,
                    }
                    for tenant_id in tenant_ids
                ]
            )
            .on_conflict_do_nothing(index_elements=["tenant_id", "product_code"])
        )

    for product_code, _, _ in _PRODUCTS:
        bind.execute(
            postgresql.insert(configurations)
            .values(
                [
                    {
                        "tenant_id": tenant_id,
                        "product_code": product_code,
                        "configuration": {},
                        "created_at": now,
                        "updated_at": now,
                    }
                    for tenant_id in tenant_ids
                ]
            )
            .on_conflict_do_nothing(index_elements=["tenant_id", "product_code"])
        )


def downgrade() -> None:
    # Backfill is intentionally retained: subsequent user changes to product
    # entitlements, installations and configurations must never be discarded.
    pass
