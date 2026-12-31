"""Проверка отдельной локальной организации перед приёмкой склада, только чтение.

Запуск из backend: python -X utf8 -m deploy.warehouse_p14_preflight [--tenant-id UUID].
UUID — уникальный идентификатор организации. Новые базы и организации не создаются.
"""

import argparse
import asyncio
import json
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.engine import make_url

from app.core.config import get_settings
from app.core.database import dispose_core_database, get_core_session_factory
from app.modules.product_registry.models import TenantProductInstallation
from app.platform_core.database_registry.models import DatabaseCluster, TenantDatabasePlacement
from app.platform_core.database_registry.runtime import create_tenant_database_resolver
from app.platform_core.identity.models import Membership, Organization, User

ISOLATED_PREFIX = "wms-p14-"


def require_local_core(environment: str, url: str | None) -> None:
    if environment != "local" or not url:
        raise ValueError("Нужен настроенный локальный контур с отдельной базой ядра.")
    parsed = make_url(url)
    if (
        parsed.drivername != "postgresql+asyncpg"
        or parsed.host not in {"localhost", "127.0.0.1"}
        or parsed.port != 5434
    ):
        raise ValueError("Разрешён только локальный PostgreSQL на порту 5434.")


def require_isolated_target(slug: str, host: str, port: int, state: str) -> None:
    if not slug.startswith(ISOLATED_PREFIX) or len(slug) <= len(ISOLATED_PREFIX):
        raise ValueError("Нужна отдельная приёмочная организация с префиксом wms-p14-.")
    if host not in {"localhost", "127.0.0.1"} or port != 5434 or state != "ready":
        raise ValueError("Размещение приёмочной организации должно быть готовым и локальным.")


async def preflight(tenant_id: UUID | None) -> dict[str, object]:
    settings = get_settings()
    require_local_core(settings.environment, settings.core_database_url)
    async with get_core_session_factory()() as session:
        await session.execute(text("SET TRANSACTION READ ONLY"))
        query = (
            select(Organization, TenantDatabasePlacement, DatabaseCluster)
            .join(TenantDatabasePlacement, TenantDatabasePlacement.tenant_id == Organization.id)
            .join(DatabaseCluster, DatabaseCluster.id == TenantDatabasePlacement.cluster_id)
            .where(Organization.is_active.is_(True), DatabaseCluster.is_active.is_(True))
        )
        query = query.where(
            Organization.id == tenant_id
            if tenant_id
            else Organization.slug.startswith(ISOLATED_PREFIX)
        )
        targets = (await session.execute(query)).all()
        if not targets:
            return {"ready": False, "reason": "isolated_organization_missing", "writes": False}
        if len(targets) != 1:
            return {"ready": False, "reason": "select_one_organization", "writes": False}
        organization, placement, cluster = targets[0]
        require_isolated_target(organization.slug, cluster.host, cluster.port, placement.status)
        owner = await session.scalar(
            select(Membership.user_id)
            .join(User, User.id == Membership.user_id)
            .where(
                Membership.tenant_id == organization.id,
                Membership.role_code == "owner",
                Membership.is_active.is_(True),
                User.is_active.is_(True),
            )
        )
        if owner is None:
            return {"ready": False, "reason": "active_owner_missing", "writes": False}
        selected_id, placement_id = organization.id, placement.id

    resolver = create_tenant_database_resolver(settings)
    try:
        factory = await resolver.get_background_session_factory(selected_id)
        async with factory() as session:
            await session.execute(text("SET TRANSACTION READ ONLY"))
            identity = (
                await session.execute(
                    text(
                        "SELECT tenant_id, placement_id FROM tenant_database_identity "
                        "WHERE singleton_id=1"
                    )
                )
            ).one()
            if identity.tenant_id != selected_id or identity.placement_id != placement_id:
                raise ValueError("Идентичность подключённой базы не совпала с реестром.")
            installations = list(
                await session.scalars(
                    select(TenantProductInstallation).where(
                        TenantProductInstallation.tenant_id == selected_id
                    )
                )
            )
            return {
                "ready": True,
                "tenant_id": str(selected_id),
                "placement_id": str(placement_id),
                "products": {item.product_code: item.status for item in installations},
                "writes": False,
            }
    finally:
        await resolver.dispose()


async def main() -> None:
    parser = argparse.ArgumentParser(
        description="Проверка приёмочной организации без изменений данных."
    )
    parser.add_argument("--tenant-id", type=UUID)
    args = parser.parse_args()
    try:
        result = await preflight(args.tenant_id)
        print(json.dumps(result, ensure_ascii=False))
        if not result["ready"]:
            raise SystemExit(2)
    except Exception as error:
        # Текст исключения может содержать реквизиты подключения; выводим только тип.
        print(json.dumps({"ready": False, "error_type": type(error).__name__, "writes": False}))
        raise SystemExit(2) from None
    finally:
        await dispose_core_database()


if __name__ == "__main__":
    asyncio.run(main())
