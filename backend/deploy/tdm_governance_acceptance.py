"""Локальная приёмка запрета и его снятия без удаления баз и выдачи полномочий.

Запуск: python -X utf8 -m deploy.tdm_governance_acceptance
    --tenant-id UUID --allow-local-changes
Цель — только помеченная организация core-check-*, созданная приёмкой регистрации.
Сохраняет историю одного тестового запрета, не создаёт заявки на физическое удаление.
"""

import argparse
import asyncio
from datetime import UTC, datetime
from uuid import UUID, uuid4

import httpx
from sqlalchemy import select
from sqlalchemy.engine import make_url

from app.core.config import get_settings
from app.core.database import dispose_core_database, get_core_session_factory
from app.core.security import create_access_token
from app.platform_core.database_registry.deletion_governance import configured_operator_ids
from app.platform_core.database_registry.models import DatabaseCluster, TenantDatabasePlacement
from app.platform_core.identity.models import Membership, Organization, User


async def run(tenant_id: UUID) -> None:
    settings = get_settings()
    url = make_url(settings.core_database_url or "")
    if (
        settings.environment != "local"
        or url.host not in {"localhost", "127.0.0.1"}
        or url.port != 5434
        or url.database != "crystal_platform_core"
    ):
        raise RuntimeError("Нужна текущая локальная Core DB на порту 5434.")
    operators = configured_operator_ids()
    async with get_core_session_factory()() as session:
        organization = await session.get(Organization, tenant_id)
        placement = await session.scalar(
            select(TenantDatabasePlacement).where(
                TenantDatabasePlacement.tenant_id == tenant_id,
            )
        )
        if (
            organization is None
            or not organization.slug.startswith("core-check-")
            or placement is None
        ):
            raise RuntimeError("Целью должна быть проверочная организация core-check-*.")
        cluster = await session.get(DatabaseCluster, placement.cluster_id)
        if (
            cluster is None
            or cluster.host not in {"localhost", "127.0.0.1"}
            or cluster.port != 5434
        ):
            raise RuntimeError("Размещение организации должно быть локальным.")
        actor_id = await session.scalar(
            select(User.id)
            .where(
                User.id.in_(operators),
                User.is_active.is_(True),
            )
            .order_by(User.id)
            .limit(1)
        )
        owner_id = await session.scalar(
            select(Membership.user_id).where(
                Membership.tenant_id == tenant_id,
                Membership.role_code == "owner",
                Membership.is_active.is_(True),
            )
        )
        if actor_id is None or owner_id is None or owner_id in operators:
            raise RuntimeError("Нужны действующий оператор и независимый проверочный владелец.")
    async with httpx.AsyncClient(
        base_url="http://127.0.0.1:8001/api/v1/",
        trust_env=False,
        timeout=30,
        headers={"Authorization": "Bearer " + create_access_token(actor_id)},
    ) as client:
        path = f"platform/tdm/tenants/{tenant_id}"
        response = await client.get(
            path + "/legal-holds",
            headers={
                "Authorization": "Bearer " + create_access_token(owner_id),
            },
        )
        assert response.status_code == 403
        print("OK 01: роль владельца организации не даёт прав оператора", flush=True)
        body = {
            "reference": "LOCAL-CHECK-" + uuid4().hex[:12],
            "reason": "Локальная приёмка реестра без удаления баз",
        }
        response = await client.post(
            path + "/legal-holds",
            json=body,
            headers={
                "Idempotency-Key": str(uuid4()),
            },
        )
        assert response.status_code == 201
        hold_id = UUID(response.json()["id"])
        print(f"OK 02: постоянный запрет создан; запись {hold_id}", flush=True)
        try:
            response = await client.get(path + "/legal-holds")
            assert response.status_code == 200 and any(
                row["id"] == str(hold_id) and row["released_at"] is None for row in response.json()
            )
            response = await client.post(
                path + "/deletion-approvals",
                json={
                    **body,
                    "backup_operation_id": str(uuid4()),
                    "retention_not_before": datetime.now(UTC).isoformat(),
                },
                headers={"Idempotency-Key": str(uuid4())},
            )
            assert (
                response.status_code == 409
                and response.json()["error"]["code"] == "tenant_legal_hold"
            )
            print("OK 03: действующий запрет блокирует заявку на удаление", flush=True)
        finally:
            released = await client.post(
                path + f"/legal-holds/{hold_id}/release",
                json={
                    "reason": "Проверка завершена; снимается только созданный ею запрет",
                },
            )
            assert released.status_code == 200 and released.json()["released_at"] is not None
        response = await client.get(path + "/legal-holds")
        assert response.status_code == 200 and any(
            row["id"] == str(hold_id) and row["release_reason"] for row in response.json()
        )
        print("OK 04: запрет снят, постоянная история доступна", flush=True)
        response = await client.post(
            path + "/deletion-approvals",
            json={
                **body,
                "backup_operation_id": str(uuid4()),
                "retention_not_before": datetime.now(UTC).isoformat(),
            },
            headers={"Idempotency-Key": str(uuid4())},
        )
        assert (
            response.status_code == 409
            and response.json()["error"]["code"] == "tdm_backup_not_verified"
        )
        print("OK 05: без настоящей резервной копии заявка не создаётся", flush=True)
    print(
        "Пять сценариев пройдены. Удаление баз не запускалось; полномочия не менялись.", flush=True
    )


async def main(tenant_id: UUID) -> None:
    try:
        await run(tenant_id)
    finally:
        await dispose_core_database()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenant-id", required=True, type=UUID)
    parser.add_argument("--allow-local-changes", required=True, action="store_true")
    arguments = parser.parse_args()
    try:
        asyncio.run(main(arguments.tenant_id))
    except Exception as exc:
        raise SystemExit(f"Приёмка не завершена: {type(exc).__name__}") from None
