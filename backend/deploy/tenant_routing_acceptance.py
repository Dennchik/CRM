"""Проверка локальной маршрутизации Core/Tenant только чтением, без новых организаций.

Запуск из backend: python -X utf8 -m deploy.tenant_routing_acceptance
Не применяет миграции, не меняет продукты и бизнес-данные. Токены не выводятся.
"""

import asyncio

import httpx
from sqlalchemy import select, text
from sqlalchemy.engine import make_url

from app.core.config import get_settings
from app.core.database import dispose_core_database, get_core_session_factory
from app.core.security import create_access_token
from app.platform_core.database_registry.models import DatabaseCluster, TenantDatabasePlacement
from app.platform_core.database_registry.runtime import create_tenant_database_resolver
from app.platform_core.identity.models import Membership, Organization, User


async def run() -> None:
    settings = get_settings()
    if settings.environment != "local" or not settings.core_database_url:
        raise RuntimeError("Проверка разрешена только в локальном Core/Tenant-контуре.")
    core_url = make_url(settings.core_database_url)
    if core_url.host not in {"localhost", "127.0.0.1"} or core_url.port != 5434:
        raise RuntimeError("Разрешён только локальный PostgreSQL:5434.")
    async with get_core_session_factory()() as session:
        targets = list(
            (
                await session.execute(
                    select(TenantDatabasePlacement, DatabaseCluster, Membership.user_id)
                    .select_from(TenantDatabasePlacement)
                    .join(DatabaseCluster, DatabaseCluster.id == TenantDatabasePlacement.cluster_id)
                    .join(Organization, Organization.id == TenantDatabasePlacement.tenant_id)
                    .join(Membership, Membership.tenant_id == Organization.id)
                    .join(User, User.id == Membership.user_id)
                    .where(
                        TenantDatabasePlacement.status == "ready",
                        DatabaseCluster.is_active.is_(True),
                        Organization.is_active.is_(True),
                        Membership.is_active.is_(True),
                        Membership.role_code == "owner",
                        User.is_active.is_(True),
                    )
                )
            ).all()
        )
        memberships = set(
            (
                await session.execute(
                    select(Membership.tenant_id, Membership.user_id).where(
                        Membership.is_active.is_(True)
                    )
                )
            ).all()
        )
    if not targets:
        raise RuntimeError("Нет готовых организаций с активным владельцем.")
    # Проверяем все адреса до первого подключения к базам организаций.
    if any(c.host not in {"localhost", "127.0.0.1"} or c.port != 5434 for _, c, _ in targets):
        raise RuntimeError("Реестр содержит внешнее размещение; проверка остановлена.")
    resolver = create_tenant_database_resolver(settings)
    requests = isolation_checks = 0
    try:
        async with httpx.AsyncClient(
            base_url="http://127.0.0.1:8001/api/v1/",
            trust_env=False,
            timeout=30,
        ) as client:
            for placement, _cluster, owner_id in targets:
                tenant_id = placement.tenant_id
                factory = await resolver.get_background_session_factory(tenant_id)
                async with factory() as tenant_session:
                    identity = (
                        await tenant_session.execute(
                            text(
                                "SELECT tenant_id, placement_id FROM tenant_database_identity "
                                "WHERE singleton_id=1"
                            )
                        )
                    ).one()
                    assert identity.tenant_id == tenant_id and identity.placement_id == placement.id
                headers = {
                    "Authorization": "Bearer " + create_access_token(owner_id),
                    "X-Tenant-ID": str(tenant_id),
                }
                organization = await client.get("organizations/current", headers=headers)
                assert organization.status_code == 200 and organization.json()["id"] == str(
                    tenant_id
                )
                products = await client.get("organizations/current/products", headers=headers)
                assert products.status_code == 200
                requests += 2
                active = {
                    product["product_code"]
                    for product in products.json()
                    if product["entitlement_status"] == "granted"
                    and product["installation_status"] == "active"
                }
                for code, path in (
                    ("crm", "companies"),
                    ("tasks", "tasks"),
                    ("warehouse", "warehouse/warehouses"),
                ):
                    result = await client.get(path, headers=headers)
                    expected = 200 if code in active else 409
                    assert result.status_code == expected, f"{code}: ожидалось {expected}"
                    requests += 1
                foreign = next(
                    (
                        other.tenant_id
                        for other, _, _ in targets
                        if (other.tenant_id, owner_id) not in memberships
                    ),
                    None,
                )
                if foreign is not None:
                    denied = await client.get(
                        "organizations/current",
                        headers={
                            **headers,
                            "X-Tenant-ID": str(foreign),
                        },
                    )
                    assert denied.status_code == 403
                    requests += 1
                    isolation_checks += 1
        assert isolation_checks > 0, "Нужны независимые организации для проверки изоляции."
        print(
            f"OK: размещений {len(targets)}, HTTP-проверок {requests}, "
            f"отказов чужому контексту {isolation_checks}. Данные не изменялись.",
            flush=True,
        )
    finally:
        await resolver.dispose()


async def main() -> None:
    try:
        await run()
    finally:
        await dispose_core_database()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as exc:
        raise SystemExit(f"Проверка маршрутизации не завершена: {type(exc).__name__}") from None
