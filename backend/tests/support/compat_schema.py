"""Совместимость старой цепочки миграций с новыми схемами только в тестовой БД."""

from pathlib import Path

from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, text
from sqlalchemy.engine import Connection

from app.db.metadata import CORE_METADATA, TENANT_METADATA

BACKEND_DIR = Path(__file__).resolve().parents[2]
CORE_EXTENSION_TABLES = (
    "database_clusters",
    "tenant_database_placements",
    "tenant_database_operations",
    "platform_audit_log",
    "core_outbox_events",
    "core_inbox_messages",
    "core_event_attempts",
    "tenant_legal_holds",
    "tenant_deletion_approvals",
)
WAREHOUSE_EXTENSION_TABLES = (
    "warehouse_units",
    "warehouse_documents",
    "warehouse_document_lines",
    "warehouse_stock_movements",
    "warehouse_stock_balances",
    "warehouse_reservations",
    "warehouse_reservation_entries",
    "warehouse_command_results",
    "warehouse_document_history",
)


def _assert_test_connection(connection: Connection) -> None:
    url = connection.engine.url
    if url.database != "crystal_crm_test" or url.host not in {"localhost", "127.0.0.1", "::1"}:
        raise RuntimeError(
            "Изменение совместимой схемы разрешено только в локальной crystal_crm_test."
        )


def prepare_test_extensions(connection: Connection) -> None:
    """Применяет настоящие снимки новых схем поверх тестовой legacy-схемы."""
    _assert_test_connection(connection)
    for domain, revision, marker in (
        ("tenant", "warehouse_0002", "warehouse_units"),
        ("core", "core_0002", "core_outbox_events"),
        ("core", "core_0003", "tenant_legal_holds"),
        ("core", "core_0004", "uq_memberships_active_owner_per_tenant"),
        ("core", "core_0005", "ck_memberships_role_code"),
    ):
        if domain == "core":
            CORE_METADATA.create_all(
                connection,
                tables=[CORE_METADATA.tables[name] for name in CORE_EXTENSION_TABLES[:4]],
            )
        inspector = inspect(connection)
        if revision == "core_0004":
            indexes = {item["name"] for item in inspector.get_indexes("memberships")}
            if marker in indexes:
                continue
        elif revision == "core_0005":
            checks = {
                item["name"] for item in inspector.get_check_constraints("memberships")
            }
            if marker in checks:
                continue
        elif inspector.has_table(marker):
            continue
        configuration = Config(str(BACKEND_DIR / f"alembic-{domain}.ini"))
        configuration.set_main_option("script_location", str(BACKEND_DIR / f"migrations_{domain}"))
        migration = ScriptDirectory.from_config(configuration).get_revision(revision)
        assert migration is not None
        with Operations.context(MigrationContext.configure(connection)):
            migration.module.upgrade()


def remove_test_extensions(connection: Connection) -> None:
    """Убирает поздние дополнения до проверки исторического downgrade, без CASCADE."""
    _assert_test_connection(connection)
    if inspect(connection).has_table("warehouse_products"):
        connection.execute(text("ALTER TABLE warehouse_products DROP COLUMN IF EXISTS unit_id"))
    for metadata, names in (
        (TENANT_METADATA, WAREHOUSE_EXTENSION_TABLES),
        (CORE_METADATA, CORE_EXTENSION_TABLES),
    ):
        metadata.drop_all(connection, tables=[metadata.tables[name] for name in names])
    for function in (
        "warehouse_reject_history_change",
        "warehouse_guard_document",
        "warehouse_guard_line",
        "warehouse_guard_movement",
        "warehouse_guard_command",
        "warehouse_guard_unit",
        "core_event_immutable_history",
        "core_event_guard_fact",
        "tenant_legal_hold_guard",
        "tenant_deletion_approval_guard",
    ):
        connection.execute(text(f"DROP FUNCTION IF EXISTS {function}()"))
