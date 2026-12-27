"""Сохранение Activity и Comment при удалении CRM-сущности."""

import sqlalchemy as sa
from alembic import op

revision = "0022_history_snapshots"
down_revision = "0021_crm_tenant_fk"
branch_labels = None
depends_on = None

TARGETS = (
    (
        "deal",
        "deals",
        "deal_id",
        "fk_activities_deal_id_deals",
        "fk_comments_deal_id_deals",
    ),
    (
        "company",
        "companies",
        "company_id",
        "fk_activities_company_id_companies",
        "fk_comments_company_id_companies",
    ),
    (
        "contact",
        "contacts",
        "contact_id",
        "fk_activities_contact_id_contacts",
        "fk_comments_contact_id_contacts",
    ),
    (
        "lead",
        "leads",
        "lead_id",
        "fk_activities_lead_id_leads",
        "fk_comments_lead_id_leads",
    ),
)
ACTIVITY_SNAPSHOTS = (
    "deal_title_snapshot",
    "company_name_snapshot",
    "contact_name_snapshot",
    "lead_title_snapshot",
)


def _assert_targets_are_valid(bind) -> None:
    invalid_comments = bind.execute(
        sa.text(
            """
            SELECT count(*)
              FROM comments
             WHERE ((deal_id IS NOT NULL)::int
                  + (company_id IS NOT NULL)::int
                  + (contact_id IS NOT NULL)::int
                  + (lead_id IS NOT NULL)::int) <> 1
            """
        )
    ).scalar_one()
    if invalid_comments:
        raise RuntimeError(
            f"0022 остановлена: найдено {invalid_comments} комментариев "
            "с некорректным числом target-ссылок"
        )

    for target_type, parent, column, _, _ in TARGETS:
        for child_table in ("activities", "comments"):
            invalid = bind.execute(
                sa.text(
                    f"""
                    SELECT count(*)
                      FROM {child_table} AS child
                      LEFT JOIN {parent} AS parent
                        ON parent.id = child.{column}
                     WHERE child.{column} IS NOT NULL
                       AND (
                            parent.id IS NULL
                            OR parent.tenant_id <> child.tenant_id
                       )
                    """
                )
            ).scalar_one()
            if invalid:
                raise RuntimeError(
                    f"0022 остановлена: {invalid} ссылок {child_table}.{column} "
                    f"не принадлежат tenant записи ({target_type})"
                )


def upgrade() -> None:
    bind = op.get_bind()
    _assert_targets_are_valid(bind)

    op.add_column("activities", sa.Column("deal_title_snapshot", sa.String(500), nullable=True))
    op.add_column("activities", sa.Column("company_name_snapshot", sa.String(500), nullable=True))
    op.add_column("activities", sa.Column("contact_name_snapshot", sa.String(500), nullable=True))
    op.add_column("activities", sa.Column("lead_title_snapshot", sa.String(500), nullable=True))
    op.add_column("comments", sa.Column("target_type", sa.String(20), nullable=True))
    op.add_column("comments", sa.Column("target_name", sa.String(500), nullable=True))

    # Существующие Comment остаются привязанными к живой цели.
    # Snapshot заполняется только в delete service непосредственно перед detach.
    op.drop_constraint("ck_comments_single_target", "comments", type_="check")
    op.create_check_constraint(
        "ck_comments_single_target_or_snapshot",
        "comments",
        "(((deal_id IS NOT NULL)::int + (company_id IS NOT NULL)::int "
        "+ (contact_id IS NOT NULL)::int + (lead_id IS NOT NULL)::int = 1 "
        "AND target_type IS NULL AND target_name IS NULL) OR "
        "((deal_id IS NULL)::int + (company_id IS NULL)::int "
        "+ (contact_id IS NULL)::int + (lead_id IS NULL)::int = 4 "
        "AND target_type IN ('deal', 'company', 'contact', 'lead') "
        "AND target_name IS NOT NULL))",
    )

    for target_type, table, column, activity_old, comment_old in TARGETS:
        op.drop_constraint(activity_old, "activities", type_="foreignkey")
        op.drop_constraint(comment_old, "comments", type_="foreignkey")
        op.create_foreign_key(
            f"fk_activities_{target_type}_tenant",
            "activities",
            table,
            ["tenant_id", column],
            ["tenant_id", "id"],
            ondelete="RESTRICT",
        )
        op.create_foreign_key(
            f"fk_comments_{target_type}_tenant",
            "comments",
            table,
            ["tenant_id", column],
            ["tenant_id", "id"],
            ondelete="RESTRICT",
        )


def downgrade() -> None:
    bind = op.get_bind()
    activity_filter = " OR ".join(f"{column} IS NOT NULL" for column in ACTIVITY_SNAPSHOTS)
    activity_count = bind.execute(
        sa.text(f"SELECT count(*) FROM activities WHERE {activity_filter}")
    ).scalar_one()
    comment_count = bind.execute(
        sa.text(
            "SELECT count(*) FROM comments WHERE target_type IS NOT NULL OR target_name IS NOT NULL"
        )
    ).scalar_one()
    if activity_count or comment_count:
        raise RuntimeError(
            "Нельзя откатить 0022: есть snapshot-история без исходных target-ссылок. "
            "Сначала выполните отдельную процедуру восстановления/экспорта."
        )

    for target_type, table, column, activity_old, comment_old in reversed(TARGETS):
        op.drop_constraint(f"fk_activities_{target_type}_tenant", "activities", type_="foreignkey")
        op.drop_constraint(f"fk_comments_{target_type}_tenant", "comments", type_="foreignkey")
        op.create_foreign_key(
            activity_old, "activities", table, [column], ["id"], ondelete="SET NULL"
        )
        op.create_foreign_key(comment_old, "comments", table, [column], ["id"], ondelete="CASCADE")

    op.drop_constraint("ck_comments_single_target_or_snapshot", "comments", type_="check")
    op.create_check_constraint(
        "ck_comments_single_target",
        "comments",
        "(deal_id IS NOT NULL)::int + (company_id IS NOT NULL)::int "
        "+ (contact_id IS NOT NULL)::int + (lead_id IS NOT NULL)::int = 1",
    )
    op.drop_column("comments", "target_name")
    op.drop_column("comments", "target_type")
    for column in reversed(ACTIVITY_SNAPSHOTS):
        op.drop_column("activities", column)
