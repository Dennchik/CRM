"""Проверки защиты локального восстановления без создания баз и копий."""

import hashlib
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy.dialects import postgresql

from app.platform_core.database_registry.ports import DatabaseCredentials
from deploy.tdm import windows_restore_acceptance as acceptance


def plan():
    run = uuid4()
    return acceptance.RestorePlan(
        run_id=run,
        tenant_id=acceptance.TENANT,
        placement_id=uuid4(),
        placement_version=1,
        credential_version=1,
        cluster_id=uuid4(),
        host="127.0.0.1",
        port=5434,
        source_database="unit_source",
        source_instance_id=uuid4(),
        target_database="p4_restore_" + run.hex[:20],
    )


def test_accepts_only_reviewable_new_target():
    value = plan()
    acceptance.validate_plan(value)
    assert value.target_database != value.source_database
    acceptance.validate_plan(value.model_copy(update={"host": "localhost"}))


@pytest.mark.parametrize(
    "change",
    [
        {"tenant_id": uuid4()},
        {"host": "external.invalid"},
        {"port": 5432},
        {"target_database": "crystal_crm"},
        {"target_database": "p4_restore_other"},
        {"placement_version": 0},
        {"credential_version": 0},
    ],
)
def test_rejects_foreign_or_unreviewed_target(change):
    with pytest.raises(acceptance.AcceptanceError):
        acceptance.validate_plan(plan().model_copy(update=change))


def test_source_and_destination_cannot_coincide():
    value = plan()
    with pytest.raises(acceptance.AcceptanceError):
        acceptance.validate_plan(
            value.model_copy(update={"source_database": value.target_database})
        )


def test_plan_forbids_credentials_and_arbitrary_fields():
    payload = plan().model_dump()
    with pytest.raises(ValidationError):
        acceptance.RestorePlan(**payload, password="unit-secret")


@pytest.mark.parametrize("confirmation", [None, "unit_source", "p4_restore_other"])
async def test_bad_confirmation_stops_before_database_and_secret_access(confirmation, monkeypatch):
    value = plan()
    document = SimpleNamespace(is_file=lambda: True, read_text=lambda **_: value.model_dump_json())
    settings = Mock(side_effect=AssertionError("Не читать окружение или базы"))
    monkeypatch.setattr(acceptance, "get_settings", settings)
    monkeypatch.setattr(acceptance, "os", SimpleNamespace(name="nt"))
    with pytest.raises(acceptance.AcceptanceError, match="explicit_target_confirmation_required"):
        await acceptance.execute(document, apply=True, confirmed_target=confirmation)
    settings.assert_not_called()


def test_child_process_gets_credentials_only_in_its_environment(monkeypatch):
    monkeypatch.setenv("CRYSTAL_CORE_DATABASE_URL", "unit-private-url")
    monkeypatch.setenv("PGSERVICE", "foreign-service")
    monkeypatch.setenv("PGPASSWORD", "old-password")
    value = plan()
    environment = acceptance.child_environment(
        value, DatabaseCredentials("unit-role", "unit-secret"), value.target_database, "require"
    )
    assert environment["PGPASSWORD"] == "unit-secret"
    assert environment["PGDATABASE"] == value.target_database
    assert environment["PGHOST"] == value.host
    assert "CRYSTAL_CORE_DATABASE_URL" not in environment
    assert "PGSERVICE" not in environment
    assert acceptance.os.environ["PGPASSWORD"] == "old-password"


async def test_unknown_executable_is_rejected_before_launch(monkeypatch):
    launch = AsyncMock()
    monkeypatch.setattr(acceptance.asyncio, "create_subprocess_exec", launch)
    with pytest.raises(acceptance.AcceptanceError, match="unexpected_postgresql_tool"):
        await acceptance.run_tool("cmd", [])
    launch.assert_not_awaited()


class FingerprintConnection:
    dialect = postgresql.dialect()

    def __init__(self, values, count=None):
        self.values = values
        self.count = len(values) if count is None else count
        self.statements = []

    async def execute(self, query):
        self.statements.append(str(query))

    async def scalars(self, query):
        return ["table with space"]

    async def scalar(self, query):
        self.statements.append(str(query))
        return self.count

    @asynccontextmanager
    async def stream(self, query):
        self.statements.append(str(query))

        async def values():
            for value in self.values:
                yield (value,)

        yield values()


async def test_fingerprint_detects_changed_values_with_equal_row_count():
    first = FingerprintConnection(['{"name": "А"}', '{"name": "Б"}'])
    second = FingerprintConnection(['{"name": "А"}', '{"name": "В"}'])
    original = await acceptance.fingerprints(first)
    changed = await acceptance.fingerprints(second)
    assert original != changed
    assert original["table with space"]["rows"] == changed["table with space"]["rows"]
    expected = hashlib.sha256('{"name": "А"}\n{"name": "Б"}\n'.encode()).hexdigest()
    assert original["table with space"]["sha256"] == expected
    assert any('public."table with space"' in query for query in first.statements)


async def test_row_limit_stops_before_streaming_large_table():
    connection = FingerprintConnection([], count=acceptance.MAX_ROWS + 1)
    with pytest.raises(acceptance.AcceptanceError, match="acceptance_row_limit_exceeded"):
        await acceptance.fingerprints(connection)
    assert not any("to_jsonb" in query for query in connection.statements)
