"""Включение typed relationship policies для существующих организаций."""

import sqlalchemy as sa
from alembic import op

revision = "0025_typed_relationship_policies"
down_revision = "0024_product_relationships"
branch_labels = None
depends_on = None

TYPED_RELATION_CODES = (
    "tasks.task_deal_context",
    "crm.deal_company",
    "crm.deal_contact",
    "crm.deal_lead",
    "tasks.task_company",
    "tasks.task_contact",
    "tasks.task_lead",
    "crm.contact_company",
    "crm.lead_company",
    "crm.lead_contact",
)


def upgrade() -> None:
    values = ", ".join(f"('{code}')" for code in TYPED_RELATION_CODES)
    op.execute(
        sa.text(
            f"""
            INSERT INTO tenant_relationship_policies
                (tenant_id, relation_code, is_enabled)
            SELECT organizations.id, typed_codes.relation_code, TRUE
            FROM organizations
            CROSS JOIN (VALUES {values}) AS typed_codes(relation_code)
            ON CONFLICT (tenant_id, relation_code) DO NOTHING
            """
        )
    )


def downgrade() -> None:
    bind = op.get_bind()
    customized_count = bind.execute(
        sa.text(
            """
            SELECT count(*)
            FROM tenant_relationship_policies
            WHERE relation_code IN :relation_codes
              AND (is_enabled IS DISTINCT FROM TRUE OR changed_by IS NOT NULL)
            """
        ).bindparams(sa.bindparam("relation_codes", expanding=True, value=TYPED_RELATION_CODES))
    ).scalar_one()
    if customized_count:
        raise RuntimeError(
            "Нельзя откатить 0025: typed relationship policies изменялись организациями."
        )

    op.execute(
        sa.text(
            """
            DELETE FROM tenant_relationship_policies
            WHERE relation_code IN :relation_codes
            """
        ).bindparams(sa.bindparam("relation_codes", expanding=True, value=TYPED_RELATION_CODES))
    )
