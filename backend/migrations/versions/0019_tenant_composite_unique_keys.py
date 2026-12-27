"""Составные уникальные ключи для tenant-aware внешних ключей."""

from alembic import op

revision = "0019_tenant_keys"
down_revision = "0018_task_templates"
branch_labels = None
depends_on = None

CONSTRAINTS = (
    ("companies", "uq_companies_tenant_id_id"),
    ("contacts", "uq_contacts_tenant_id_id"),
    ("deals", "uq_deals_tenant_id_id"),
    ("leads", "uq_leads_tenant_id_id"),
    ("pipeline_stages", "uq_pipeline_stages_tenant_id_id"),
    ("pipelines", "uq_pipelines_tenant_id_id"),
    ("projects", "uq_projects_tenant_id_id"),
    ("tags", "uq_tags_tenant_id_id"),
)


def upgrade() -> None:
    for table, name in CONSTRAINTS:
        op.create_unique_constraint(name, table, ["tenant_id", "id"])


def downgrade() -> None:
    for table, name in reversed(CONSTRAINTS):
        op.drop_constraint(name, table, type_="unique")
