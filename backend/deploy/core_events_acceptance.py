"""Сквозная локальная приёмка Core Outbox → TDM → отдельная база организации.

Запуск из backend: python -m deploy.core_events_acceptance --allow-local-changes
Создаёт одну помеченную организацию через HTTP и тестового сотрудника с задачей.
Миграции новой организации выполняет штатный Worker. Ничего не удаляет.
"""

import argparse
import asyncio
import secrets
from time import monotonic
from typing import Any
from uuid import UUID, uuid4

import httpx
from sqlalchemy import func, select, text
from sqlalchemy.engine import make_url

from app.core.config import get_settings
from app.core.database import dispose_core_database, get_core_session_factory
from app.core.security import create_access_token, hash_password
from app.platform_core.database_registry.lifecycle import TenantDatabaseLifecycleService
from app.platform_core.database_registry.models import (
    DatabaseCluster,
    TenantDatabaseOperation,
    TenantDatabasePlacement,
)
from app.platform_core.database_registry.runtime import create_secret_provider
from app.platform_core.events.models import CoreInboxMessage, CoreOutboxEvent
from app.platform_core.events.schemas import (
    MembershipDeactivated,
    OperationCompleted,
    ProvisionRequested,
)
from app.platform_core.identity.models import Membership, Organization, User


async def run() -> None:
    settings = get_settings()
    if settings.environment != "local" or not settings.core_database_url:
        raise RuntimeError("Нужен локальный контур с отдельной Core DB.")
    core_url = make_url(settings.core_database_url)
    if core_url.host not in {"localhost", "127.0.0.1"} or core_url.port != 5434:
        raise RuntimeError("Разрешён только локальный PostgreSQL:5434.")
    factory = get_core_session_factory()
    async with factory() as session:
        cluster = await session.scalar(
            select(DatabaseCluster).where(
                DatabaseCluster.code == settings.tdm_default_cluster_code,
                DatabaseCluster.is_active.is_(True),
            )
        )
        if cluster is None or cluster.host not in {"localhost", "127.0.0.1"}:
            raise RuntimeError("Кластер регистрации должен быть локальным.")
        if cluster.port != 5434:
            raise RuntimeError("Кластер регистрации должен использовать порт 5434.")
        revision = await session.scalar(text("SELECT version_num FROM alembic_version_core"))
        events_ready = await session.scalar(
            text("SELECT to_regclass('core_outbox_events') IS NOT NULL")
        )
        if revision is None or not events_ready:
            raise RuntimeError("Сначала нужна применённая схема центральной очереди событий.")

    passed = 0

    def verified(name: str) -> None:
        nonlocal passed
        passed += 1
        print(f"OK {passed:02d}: {name}", flush=True)

    prefix = "core-check-" + uuid4().hex[:12]
    async with httpx.AsyncClient(
        base_url="http://127.0.0.1:8001/api/v1/", trust_env=False, timeout=30
    ) as client:

        async def request(method: str, path: str, expected: int = 200, **kwargs: Any) -> Any:
            response = await client.request(method, path, **kwargs)
            if response.status_code != expected:
                # Не включаем ответ, токен, пароль или параметры подключения в вывод.
                raise AssertionError(
                    f"{method} {path}: {response.status_code}, ожидалось {expected}"
                )
            return response.json() if response.content else None

        await request("GET", "health/ready")
        token = await request(
            "POST",
            "auth/register",
            202,
            json={
                "organization_name": prefix,
                "organization_slug": prefix,
                "email": prefix + "@example.com",
                "password": secrets.token_urlsafe(24),
                "full_name": "Проверка Core Outbox",
            },
        )
        client.headers["Authorization"] = "Bearer " + token["access_token"]
        profile = await request("GET", "auth/me")
        owner_id = UUID(profile["id"])
        async with factory() as session:
            tenant_id = await session.scalar(
                select(Organization.id).where(Organization.slug == prefix)
            )
            assert tenant_id is not None
        print(f"Организация приёмки: {tenant_id}", flush=True)
        client.headers["X-Tenant-ID"] = str(tenant_id)
        verified("Регистрация принята через HTTP 202")

        async def wait_operation(kind: str) -> TenantDatabaseOperation:
            deadline = monotonic() + 180
            while monotonic() < deadline:
                async with factory() as session:
                    operation = await session.scalar(
                        select(TenantDatabaseOperation).where(
                            TenantDatabaseOperation.tenant_id == tenant_id,
                            TenantDatabaseOperation.operation_type == kind,
                        )
                    )
                    if operation is not None:
                        if operation.status == "succeeded":
                            fact = await session.scalar(
                                select(CoreOutboxEvent.id).where(
                                    CoreOutboxEvent.event_key == f"tdm-completed:{operation.id}",
                                    CoreOutboxEvent.tenant_id == tenant_id,
                                    CoreOutboxEvent.event_type == OperationCompleted.event_type,
                                )
                            )
                            if fact is None:
                                raise AssertionError(
                                    "Нет факта завершения TDM; перезапустите старый Worker."
                                )
                            return operation
                        if operation.status in {"failed", "cancelled"}:
                            raise AssertionError(f"TDM {kind}: {operation.status}")
                await asyncio.sleep(1)
            raise AssertionError(f"Истекло ожидание TDM {kind}; проверьте отдельный Worker.")

        async def check_event(event_type: str, consumer: str) -> None:
            async with factory() as session:
                events = list(
                    await session.scalars(
                        select(CoreOutboxEvent).where(
                            CoreOutboxEvent.tenant_id == tenant_id,
                            CoreOutboxEvent.event_type == event_type,
                        )
                    )
                )
                assert len(events) == 1 and events[0].status == "dispatched"
                assert (
                    await session.scalar(
                        select(func.count())
                        .select_from(CoreInboxMessage)
                        .where(
                            CoreInboxMessage.event_id == events[0].id,
                            CoreInboxMessage.consumer_code == consumer,
                        )
                    )
                    == 1
                )

        await wait_operation("provision")
        await check_event(ProvisionRequested.event_type, "core.registration_tdm.v1")
        await request("GET", "organizations/current/products")
        verified("Core Outbox → Inbox → отдельный TDM Worker → доступ к продуктам HTTP 200")

        # У публичного API пока нет приглашения сотрудника: добавляем только проверочную
        # учётную запись в созданную этим запуском организацию, без прав оператора.
        member_id = uuid4()
        member_name = "Проверочный сотрудник " + prefix
        async with factory() as session, session.begin():
            session.add(
                User(
                    id=member_id,
                    email=prefix + "-member@example.com",
                    full_name=member_name,
                    password_hash=hash_password(secrets.token_urlsafe(24)),
                )
            )
            await session.flush()
            session.add(Membership(tenant_id=tenant_id, user_id=member_id, role_code="member"))
        task = await request(
            "POST",
            "tasks",
            201,
            json={
                "title": prefix,
                "owner_id": str(member_id),
            },
        )
        member_headers = {"Authorization": "Bearer " + create_access_token(member_id)}
        await request("GET", "tasks", headers=member_headers)
        verified("Сотрудник и его задача доступны до деактивации")

        path = f"organizations/members/{member_id}/deactivate"
        await request("POST", path, 204)
        await request("GET", "tasks", 403, headers=member_headers)
        operation = await wait_operation("deactivate_membership")
        await check_event(MembershipDeactivated.event_type, "core.membership_tdm.v1")
        notices = await request("GET", "organizations/membership-deactivation-notices")
        assert len(notices) == 1
        notice = notices[0]
        assert notice["member_name"] == member_name and notice["status"] == "open"
        assignment = next(a for a in notice["assignments"] if a["entity_id"] == task["id"])
        assert not assignment["is_processed"]
        assert (await request("GET", f"tasks/{task['id']}"))["owner_id"] == str(member_id)
        verified("Доступ отозван через Core; Tenant-уведомление создано, назначение сохранено")

        # Повтор после уже зафиксированного Tenant-эффекта воспроизводит повторную
        # доставку при потере подтверждения Core. Вызываем настоящий обработчик, без mock.
        async with factory() as session:
            placement = await session.get(TenantDatabasePlacement, operation.placement_id)
            assert placement is not None and placement.tenant_id == tenant_id
            assert placement.cluster_id == cluster.id
        lifecycle = TenantDatabaseLifecycleService(
            core_session_factory=factory,
            secret_provider=create_secret_provider(settings),
            artifact_store=None,
        )
        replay = await lifecycle.deactivate_membership(
            cluster,
            placement,
            user_id=member_id,
            actor_id=owner_id,
            member_name=member_name,
        )
        assert replay["notice_id"] == notice["id"]
        await request("POST", path, 204)
        await check_event(MembershipDeactivated.event_type, "core.membership_tdm.v1")
        assert len(await request("GET", "organizations/membership-deactivation-notices")) == 1
        async with factory() as session:
            assert (
                await session.scalar(
                    select(func.count())
                    .select_from(TenantDatabaseOperation)
                    .where(
                        TenantDatabaseOperation.tenant_id == tenant_id,
                        TenantDatabaseOperation.operation_type == "deactivate_membership",
                    )
                )
                == 1
            )
        verified("Повтор Tenant-стадии и HTTP-команды не дублирует уведомление, событие и TDM")

        resolved = await request(
            "POST",
            f"organizations/membership-deactivation-notices/{notice['id']}"
            f"/assignments/{assignment['id']}/process",
            json={"new_assignee_id": str(owner_id)},
        )
        assert resolved["status"] == "resolved"
        assert (await request("GET", f"tasks/{task['id']}"))["owner_id"] == str(owner_id)
        verified("Владелец вручную переназначил задачу и закрыл уведомление")
    print(f"Пройдено сценариев: {passed}. Проверочные данные сохранены.", flush=True)


async def main() -> None:
    try:
        await run()
    finally:
        await dispose_core_database()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-local-changes", action="store_true", required=True)
    parser.parse_args()
    try:
        asyncio.run(main())
    except Exception as exc:
        # Подключения и HTTP-ответы могут содержать секреты: выводим только тип.
        raise SystemExit(f"Приёмка не завершена: {type(exc).__name__}") from None
