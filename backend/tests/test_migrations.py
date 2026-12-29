import os
import subprocess
import sys
from collections.abc import AsyncIterator
from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from tests.conftest import BACKEND_DIR, TEST_DATABASE_URL
from tests.support.compat_schema import prepare_test_extensions, remove_test_extensions


def _alembic(*args: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "CRYSTAL_DATABASE_URL": TEST_DATABASE_URL, "PYTHONUTF8": "1"}
    result = subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=BACKEND_DIR,
        env=env,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert result.returncode == 0, result.stderr
    return result


@pytest.fixture(autouse=True)
async def _legacy_migration_schema(client: AsyncClient) -> AsyncIterator[None]:
    """Поздние схемы не должны блокировать проверки старых защит от отката."""
    from app.core.database import dispose_core_database, dispose_database, get_engine

    async with get_engine().begin() as connection:
        await connection.run_sync(remove_test_extensions)
    await dispose_database()
    try:
        yield
    finally:
        await dispose_core_database()
        await dispose_database()
        _alembic("upgrade", "head")
        async with get_engine().begin() as connection:
            await connection.run_sync(prepare_test_extensions)
        await dispose_database()


def test_migrations_downgrade_and_upgrade_roundtrip() -> None:
    _alembic("downgrade", "base")
    _alembic("upgrade", "head")

    current = _alembic("current")
    assert "0034_warehouse_product_entities (head)" in current.stdout


def test_legacy_autogeneration_remains_disabled() -> None:
    # check строит различия схемы, но не создаёт файл и не применяет изменения.
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "check"],
        cwd=BACKEND_DIR,
        env={**os.environ, "CRYSTAL_DATABASE_URL": TEST_DATABASE_URL, "PYTHONUTF8": "1"},
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert result.returncode != 0
    assert "Автогенерация legacy-миграций запрещена" in result.stderr


async def test_migrations_snapshot_downgrade_guard(client: AsyncClient) -> None:
    from tests.test_auth import REGISTER_PAYLOAD

    registration = await client.post(
        "/api/v1/auth/register",
        json={
            **REGISTER_PAYLOAD,
            "email": "snapshot-guard@example.com",
            "organization_slug": "snapshot-guard",
        },
    )
    token = registration.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    me = await client.get("/api/v1/auth/me", headers=headers)
    tenant_id = me.json()["memberships"][0]["tenant_id"]
    headers["X-Tenant-ID"] = tenant_id

    pipelines = await client.get("/api/v1/pipelines", headers=headers)
    stage_id = pipelines.json()["items"][0]["stages"][0]["id"]
    deal = await client.post(
        "/api/v1/deals",
        json={"title": "Snapshot guard", "stage_id": stage_id},
        headers=headers,
    )
    activity = await client.post(
        "/api/v1/activities",
        json={"kind": "note", "description": "Сохранённая история", "deal_id": deal.json()["id"]},
        headers=headers,
    )
    assert activity.status_code == 201
    assert (
        await client.delete(f"/api/v1/deals/{deal.json()['id']}", headers=headers)
    ).status_code == 204

    # Удаляем только событие этапа 5, чтобы изолированно проверить guard миграции 0022.
    from uuid import UUID

    from sqlalchemy import delete

    from app.core.database import get_session_factory
    from app.modules.events.models import OutboxEvent

    async with get_session_factory()() as session:
        await session.execute(delete(OutboxEvent).where(OutboxEvent.tenant_id == UUID(tenant_id)))
        await session.commit()
    await _clear_product_registry_data()

    # Удаление выполняется на актуальной схеме; затем проверяется защита истории 0022.
    _alembic("downgrade", "0022_history_snapshots")
    env = {**os.environ, "CRYSTAL_DATABASE_URL": TEST_DATABASE_URL, "PYTHONUTF8": "1"}
    downgrade = subprocess.run(
        [sys.executable, "-m", "alembic", "downgrade", "0021_crm_tenant_fk"],
        cwd=BACKEND_DIR,
        env=env,
        capture_output=True,
        text=True,
    )
    assert downgrade.returncode != 0
    assert "Нельзя откатить 0022" in downgrade.stderr

    current = _alembic("current")
    assert "0022_history_snapshots" in current.stdout
    _alembic("upgrade", "head")


async def test_migrations_notice_downgrade_guard(client: AsyncClient) -> None:
    from sqlalchemy import select

    from app.core.database import get_session_factory
    from app.modules.identity_access.models import User
    from tests.test_deals import _member_token

    registration = await client.post(
        "/api/v1/auth/register",
        json={
            "organization_name": "Организация уведомлений",
            "organization_slug": "notice-rollback",
            "email": "notice-rollback@example.com",
            "password": "Secure-password-123",
            "full_name": "Владелец",
        },
    )
    token = registration.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    me = await client.get("/api/v1/auth/me", headers=headers)
    tenant_id = me.json()["memberships"][0]["tenant_id"]
    headers["X-Tenant-ID"] = tenant_id

    await _member_token(tenant_id, "notice-rollback-member@example.com", "member")
    async with get_session_factory()() as session:
        member_id = str(
            await session.scalar(
                select(User.id).where(User.email == "notice-rollback-member@example.com")
            )
        )

    pipelines = await client.get("/api/v1/pipelines", headers=headers)
    stage_id = pipelines.json()["items"][0]["stages"][0]["id"]
    deal = await client.post(
        "/api/v1/deals",
        json={"title": "Сделка с историей назначения", "stage_id": stage_id, "owner_id": member_id},
        headers=headers,
    )
    assert deal.status_code == 201
    assert (
        await client.post(f"/api/v1/organizations/members/{member_id}/deactivate", headers=headers)
    ).status_code == 204
    await _clear_product_registry_data()

    env = {**os.environ, "CRYSTAL_DATABASE_URL": TEST_DATABASE_URL, "PYTHONUTF8": "1"}
    downgrade = subprocess.run(
        [sys.executable, "-m", "alembic", "downgrade", "0022_history_snapshots"],
        cwd=BACKEND_DIR,
        env=env,
        capture_output=True,
        text=True,
    )
    assert downgrade.returncode != 0
    assert "Нельзя откатить 0023" in downgrade.stderr
    current = _alembic("current")
    # Alembic откатывает транзакцию целиком: 0024 также остаётся на месте.
    assert "0034_warehouse_product_entities (head)" in current.stdout
    _alembic("upgrade", "head")


async def test_migrations_lifecycle_event_downgrade_guard(client: AsyncClient) -> None:
    from tests.test_deals import _headers, _owner
    from tests.test_relationships import _deal, _task

    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    deal = await _deal(client, headers, "Lifecycle migration guard")
    task = await _task(client, headers, "Lifecycle migration guard task")
    enabled = await client.put(
        "/api/v1/relationship-policies/tasks.task_related_to_deal",
        json={"is_enabled": True},
        headers=headers,
    )
    assert enabled.status_code == 200
    created = await client.post(
        "/api/v1/relationships",
        json={
            "relation_code": "tasks.task_related_to_deal",
            "source": {"product_code": "tasks", "entity_type": "task", "entity_id": task["id"]},
            "target": {"product_code": "crm", "entity_type": "deal", "entity_id": deal["id"]},
            "metadata": {},
        },
        headers=headers,
    )
    assert created.status_code == 201
    deleted = await client.delete(f"/api/v1/deals/{deal['id']}", headers=headers)
    assert deleted.status_code == 204

    # Очистка event-записи нужна только для изолированной проверки guard миграции 0028.
    from uuid import UUID

    from sqlalchemy import delete

    from app.core.database import get_session_factory
    from app.modules.events.models import OutboxEvent

    async with get_session_factory()() as session:
        await session.execute(delete(OutboxEvent).where(OutboxEvent.tenant_id == UUID(tenant_id)))
        await session.commit()
    await _clear_product_registry_data()

    env = {**os.environ, "CRYSTAL_DATABASE_URL": TEST_DATABASE_URL, "PYTHONUTF8": "1"}
    downgrade = subprocess.run(
        [sys.executable, "-m", "alembic", "downgrade", "0025_typed_relationship_policies"],
        cwd=BACKEND_DIR,
        env=env,
        capture_output=True,
        text=True,
    )
    assert downgrade.returncode != 0
    assert "Нельзя откатить 0028" in downgrade.stderr
    current = _alembic("current")
    assert "0034_warehouse_product_entities (head)" in current.stdout


async def test_migrations_archive_downgrade_guard(client: AsyncClient) -> None:
    from tests.test_deals import _headers, _owner

    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    company = await client.post(
        "/api/v1/companies", json={"name": "Архив для migration guard"}, headers=headers
    )
    assert company.status_code == 201
    archived = await client.post(
        f"/api/v1/companies/{company.json()['id']}/archive", headers=headers
    )
    assert archived.status_code == 200

    # Очищаем событие этапа 5, чтобы проверить guard именно миграции 0027.
    from uuid import UUID

    from sqlalchemy import delete

    from app.core.database import get_session_factory
    from app.modules.events.models import OutboxEvent

    async with get_session_factory()() as session:
        await session.execute(delete(OutboxEvent).where(OutboxEvent.tenant_id == UUID(tenant_id)))
        await session.commit()
    await _clear_product_registry_data()

    env = {**os.environ, "CRYSTAL_DATABASE_URL": TEST_DATABASE_URL, "PYTHONUTF8": "1"}
    downgrade = subprocess.run(
        [sys.executable, "-m", "alembic", "downgrade", "0026_relationship_lifecycle"],
        cwd=BACKEND_DIR,
        env=env,
        capture_output=True,
        text=True,
    )
    assert downgrade.returncode != 0
    assert "Нельзя откатить 0027" in downgrade.stderr
    current = _alembic("current")
    assert "0034_warehouse_product_entities (head)" in current.stdout


async def test_migrations_outbox_downgrade_guard(client: AsyncClient) -> None:
    from app.core.database import get_session_factory
    from app.modules.events.service import publish_event
    from tests.test_deals import _owner

    _, tenant_id = await _owner(client)
    async with get_session_factory()() as session:
        async with session.begin():
            await publish_event(
                session,
                tenant_id=tenant_id,
                event_type="tests.migration.guard",
                producer="tests",
                payload={"preserve": True},
            )
    await _clear_product_registry_data()

    env = {**os.environ, "CRYSTAL_DATABASE_URL": TEST_DATABASE_URL, "PYTHONUTF8": "1"}
    downgrade = subprocess.run(
        [sys.executable, "-m", "alembic", "downgrade", "0029_relationship_retention"],
        cwd=BACKEND_DIR,
        env=env,
        capture_output=True,
        text=True,
    )
    assert downgrade.returncode != 0
    assert "Нельзя откатить 0030_transactional_outbox_inbox" in downgrade.stderr
    current = _alembic("current")
    assert "0034_warehouse_product_entities (head)" in current.stdout


async def test_migrations_backfill_default_products_for_legacy_organizations(
    client: AsyncClient,
) -> None:
    from sqlalchemy import delete, select, text

    from app.core.database import get_engine, get_session_factory
    from app.modules.product_registry.models import (
        TenantProductConfiguration,
        TenantProductEntitlement,
        TenantProductInstallation,
    )
    from tests.test_deals import _owner

    _, tenant_id = await _owner(client)
    async with get_session_factory()() as session:
        await session.execute(
            delete(TenantProductConfiguration).where(
                TenantProductConfiguration.tenant_id == tenant_id
            )
        )
        await session.execute(
            delete(TenantProductInstallation).where(
                TenantProductInstallation.tenant_id == tenant_id
            )
        )
        await session.execute(
            delete(TenantProductEntitlement).where(TenantProductEntitlement.tenant_id == tenant_id)
        )
        await session.commit()

    async with get_engine().begin() as connection:
        # Согласуем физическую схему с revision 0032: WMS-таблицы принадлежат 0034.
        await connection.execute(text("DROP TABLE IF EXISTS warehouse_products"))
        await connection.execute(text("DROP TABLE IF EXISTS warehouses"))

    _alembic("stamp", "0032_event_schema_repair")
    _alembic("upgrade", "head")

    async with get_session_factory()() as session:
        entitlements = list(
            await session.scalars(
                select(TenantProductEntitlement).where(
                    TenantProductEntitlement.tenant_id == tenant_id
                )
            )
        )
        installations = list(
            await session.scalars(
                select(TenantProductInstallation).where(
                    TenantProductInstallation.tenant_id == tenant_id
                )
            )
        )
        configurations = list(
            await session.scalars(
                select(TenantProductConfiguration).where(
                    TenantProductConfiguration.tenant_id == tenant_id
                )
            )
        )

    assert {row.product_code for row in entitlements} == {"crm", "tasks"}
    assert all(row.status == "granted" for row in entitlements)
    assert {row.product_code for row in installations} == {"crm", "tasks"}
    assert all(row.status == "active" for row in installations)
    assert {row.product_code for row in configurations} == {"crm", "tasks"}


async def test_migrations_repair_incomplete_event_delivery_schema(client: AsyncClient) -> None:
    from sqlalchemy import inspect, text

    from app.core.database import get_engine

    async with get_engine().begin() as connection:
        await connection.execute(text("DROP TABLE event_delivery_attempts"))
        await connection.execute(text("ALTER TABLE event_deliveries DROP COLUMN replay_count"))
        # Согласуем физическую схему с revision 0031: таблицы WMS принадлежат 0034.
        await connection.execute(text("DROP TABLE IF EXISTS warehouse_products"))
        await connection.execute(text("DROP TABLE IF EXISTS warehouses"))

    _alembic("stamp", "0031_product_registry")
    _alembic("upgrade", "head")

    async with get_engine().connect() as connection:

        def verify(sync_connection) -> tuple[bool, bool]:
            inspector = inspect(sync_connection)
            columns = {column["name"] for column in inspector.get_columns("event_deliveries")}
            return "replay_count" in columns, inspector.has_table("event_delivery_attempts")

        has_replay_count, has_attempts_table = await connection.run_sync(verify)

    assert has_replay_count
    assert has_attempts_table


async def _clear_product_registry_data() -> None:
    from sqlalchemy import delete

    from app.core.database import get_session_factory
    from app.modules.product_registry.models import (
        TenantProductConfiguration,
        TenantProductEntitlement,
        TenantProductInstallation,
    )

    async with get_session_factory()() as session:
        await session.execute(delete(TenantProductConfiguration))
        await session.execute(delete(TenantProductInstallation))
        await session.execute(delete(TenantProductEntitlement))
        await session.commit()


async def test_migrations_product_registry_downgrade_guard(client: AsyncClient) -> None:
    from tests.test_deals import _owner

    await _owner(client)
    env = {**os.environ, "CRYSTAL_DATABASE_URL": TEST_DATABASE_URL, "PYTHONUTF8": "1"}
    downgrade = subprocess.run(
        [sys.executable, "-m", "alembic", "downgrade", "0030_transactional_outbox_inbox"],
        cwd=BACKEND_DIR,
        env=env,
        capture_output=True,
        text=True,
    )
    assert downgrade.returncode != 0
    assert "Нельзя откатить 0031_product_registry" in downgrade.stderr
    current = _alembic("current")
    assert "0034_warehouse_product_entities (head)" in current.stdout


async def test_migrations_product_registry_backfills_existing_organizations(
    client: AsyncClient,
) -> None:
    from tests.test_deals import _owner

    _, tenant_id = await _owner(client)
    await _clear_product_registry_data()
    env = {**os.environ, "CRYSTAL_DATABASE_URL": TEST_DATABASE_URL, "PYTHONUTF8": "1"}

    downgrade = subprocess.run(
        [sys.executable, "-m", "alembic", "downgrade", "0030_transactional_outbox_inbox"],
        cwd=BACKEND_DIR,
        env=env,
        capture_output=True,
        text=True,
    )
    assert downgrade.returncode == 0, downgrade.stderr

    upgrade = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND_DIR,
        env=env,
        capture_output=True,
        text=True,
    )
    assert upgrade.returncode == 0, upgrade.stderr

    from app.core.database import get_session_factory
    from app.modules.product_registry.models import TenantProductInstallation

    async with get_session_factory()() as session:
        installations = list(
            await session.scalars(
                select(TenantProductInstallation).where(
                    TenantProductInstallation.tenant_id == UUID(tenant_id)
                )
            )
        )
    assert {row.product_code for row in installations} == {"crm", "tasks"}
    assert all(row.status == "active" for row in installations)
