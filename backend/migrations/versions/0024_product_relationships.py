"""Универсальные дополнительные меж продуктовые отношения."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0024_product_relationships"
down_revision = "0023_membership_notices"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "product_relationships",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("relation_code", sa.String(length=100), nullable=False),
        sa.Column("definition_version", sa.Integer(), nullable=False),
        sa.Column("source_product", sa.String(length=64), nullable=False),
        sa.Column("source_type", sa.String(length=64), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("target_product", sa.String(length=64), nullable=False),
        sa.Column("target_type", sa.String(length=64), nullable=False),
        sa.Column("target_id", sa.Uuid(), nullable=False),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("archived_by", sa.Uuid(), nullable=True),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_by", sa.Uuid(), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("source_deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("target_deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("source_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("target_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.CheckConstraint(
            "definition_version > 0", name="ck_product_relationships_definition_version"
        ),
        sa.CheckConstraint(
            "length(trim(source_product)) > 0", name="ck_product_relationships_source_product"
        ),
        sa.CheckConstraint(
            "length(trim(source_type)) > 0", name="ck_product_relationships_source_type"
        ),
        sa.CheckConstraint(
            "length(trim(target_product)) > 0", name="ck_product_relationships_target_product"
        ),
        sa.CheckConstraint(
            "length(trim(target_type)) > 0", name="ck_product_relationships_target_type"
        ),
        sa.CheckConstraint(
            "length(trim(relation_code)) > 0", name="ck_product_relationships_relation_code"
        ),
        sa.CheckConstraint(
            "jsonb_typeof(metadata) = 'object'", name="ck_product_relationships_metadata_object"
        ),
        sa.CheckConstraint(
            "source_snapshot IS NULL OR jsonb_typeof(source_snapshot) = 'object'",
            name="ck_product_relationships_source_snapshot_object",
        ),
        sa.CheckConstraint(
            "target_snapshot IS NULL OR jsonb_typeof(target_snapshot) = 'object'",
            name="ck_product_relationships_target_snapshot_object",
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["archived_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["deleted_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "uq_product_relationships_active_pair",
        "product_relationships",
        [
            "tenant_id",
            "relation_code",
            "source_product",
            "source_type",
            "source_id",
            "target_product",
            "target_type",
            "target_id",
        ],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(
        "ix_product_relationships_source",
        "product_relationships",
        ["tenant_id", "source_product", "source_type", "source_id", "relation_code"],
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(
        "ix_product_relationships_target",
        "product_relationships",
        ["tenant_id", "target_product", "target_type", "target_id", "relation_code"],
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(
        "ix_product_relationships_tenant_created",
        "product_relationships",
        ["tenant_id", "created_at"],
    )

    op.create_table(
        "tenant_relationship_policies",
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("relation_code", sa.String(length=100), nullable=False),
        sa.Column("is_enabled", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("changed_by", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["changed_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("tenant_id", "relation_code"),
    )
    op.create_index(
        "ix_tenant_relationship_policies_enabled",
        "tenant_relationship_policies",
        ["tenant_id", "is_enabled"],
    )

    # Существующая связь Task.deal_id продолжает работать после включения policy enforcement.
    op.execute(
        sa.text(
            """
            INSERT INTO tenant_relationship_policies (tenant_id, relation_code, is_enabled)
            SELECT id, 'tasks.task_deal_context', TRUE
            FROM organizations
            """
        )
    )


def downgrade() -> None:
    bind = op.get_bind()
    relationship_count = bind.execute(
        sa.text("SELECT count(*) FROM product_relationships")
    ).scalar_one()
    if relationship_count:
        raise RuntimeError(
            "Нельзя откатить 0024: существуют межпродуктовые связи, включая исторические."
        )

    customized_policy_count = bind.execute(
        sa.text(
            """
            SELECT count(*)
            FROM tenant_relationship_policies
            WHERE relation_code <> 'tasks.task_deal_context'
               OR is_enabled IS DISTINCT FROM TRUE
               OR changed_by IS NOT NULL
            """
        )
    ).scalar_one()
    if customized_policy_count:
        raise RuntimeError(
            "Нельзя откатить 0024: политики межпродуктовых связей изменялись после установки."
        )

    op.drop_index(
        "ix_tenant_relationship_policies_enabled",
        table_name="tenant_relationship_policies",
    )
    op.drop_table("tenant_relationship_policies")
    op.drop_index("ix_product_relationships_tenant_created", table_name="product_relationships")
    op.drop_index("ix_product_relationships_target", table_name="product_relationships")
    op.drop_index("ix_product_relationships_source", table_name="product_relationships")
    op.drop_index(
        "uq_product_relationships_active_pair",
        table_name="product_relationships",
    )
    op.drop_table("product_relationships")
