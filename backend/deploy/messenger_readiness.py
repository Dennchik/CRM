"""План установки мессенджера: только чтение восьми ранее согласованных размещений."""

import argparse
import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import select, text

from app.bootstrap.product_registry import register_builtin_products
from app.core.config import get_settings
from app.core.database import dispose_core_database, get_core_engine, get_core_session_factory
from app.platform_core.database_registry.migrations import PRODUCT_MIGRATION_MANIFESTS
from app.platform_core.database_registry.models import DatabaseCluster, TenantDatabasePlacement
from app.platform_core.database_registry.runtime import create_tenant_database_resolver
from app.platform_core.product_registry.manifests import MESSENGER_MANIFEST
from app.platform_core.product_registry.registry import manifest_digest


async def prepare(targets_path: Path, output: Path) -> None:
    register_builtin_products()
    source = json.loads(targets_path.read_text(encoding="utf-8"))
    targets = source["targets"]
    if len(targets) != 8 or len({row["tenant_id"] for row in targets}) != 8:
        raise ValueError("Ожидаются ровно восемь ранее согласованных организаций.")
    url = get_core_engine().url
    if url.host not in {"localhost", "127.0.0.1"} or url.port != 5434:
        raise ValueError("Разрешён только текущий локальный сервер на порту 5434.")
    migration = next(
        item for item in PRODUCT_MIGRATION_MANIFESTS if item.product_code == "messenger"
    )
    result: dict[str, Any] = {
        "prepared_at": datetime.now(UTC).isoformat(),
        "mode": "read_only_plan",
        "host": url.host,
        "port": url.port,
        "target_product_version": "1.0.0",
        "target_revision": "messenger_0001",
        "source_file": migration.source_file,
        "source_checksum": migration.checksum_sha256,
        "manifest_digest": manifest_digest(MESSENGER_MANIFEST),
        "changes": [
            "Выдать организациям право использовать мессенджер, "
            "установить и активировать его через реестр продуктов",
            "Создать три новые таблицы переписки; "
            "существующие задачи, проекты и складские данные сохраняются",
            "Перезапустить локальный программный сервер и фоновый исполнитель",
            "Создать одну дополнительную приёмочную учётную запись "
            "только для участия в организации P1.4",
            "Создавать проверочные беседы только в организации P1.4",
        ],
        "targets": [],
    }
    resolver = create_tenant_database_resolver(get_settings())
    try:
        async with get_core_session_factory()() as core:
            await core.execute(text("SET TRANSACTION READ ONLY"))
            for target in targets:
                tid = UUID(target["tenant_id"])
                placement = (
                    await core.execute(
                        select(TenantDatabasePlacement, DatabaseCluster)
                        .join(
                            DatabaseCluster,
                            DatabaseCluster.id == TenantDatabasePlacement.cluster_id,
                        )
                        .where(TenantDatabasePlacement.tenant_id == tid)
                    )
                ).one()
                location, cluster = placement
                if (
                    str(location.id) != target["placement_id"]
                    or location.database_name != target["database"]
                    or location.status != "ready"
                    or cluster.host not in {"localhost", "127.0.0.1"}
                    or cluster.port != 5434
                ):
                    raise ValueError("Размещение изменилось: план необходимо пересмотреть.")
                factory = await resolver.get_background_session_factory(tid)
                async with factory() as tenant:
                    await tenant.execute(text("SET TRANSACTION READ ONLY"))
                    marker = (
                        await tenant.execute(
                            text("SELECT tenant_id,placement_id FROM tenant_database_identity")
                        )
                    ).one()
                    if marker.tenant_id != tid or marker.placement_id != location.id:
                        raise ValueError("Маркер физической базы не соответствует размещению.")
                    existing = (
                        await tenant.execute(
                            text(
                                "SELECT product_code,manifest_version,status "
                                "FROM tenant_product_installations ORDER BY product_code"
                            )
                        )
                    ).all()
                    tables = await tenant.scalar(
                        text("SELECT to_regclass('public.messenger_chats')")
                    )
                    heads = list(
                        await tenant.scalars(
                            text(
                                "SELECT version_num FROM alembic_version_tenant "
                                "ORDER BY version_num"
                            )
                        )
                    )
                    active_operations = await core.scalar(
                        text(
                            "SELECT count(*) FROM tenant_database_operations WHERE tenant_id=:tid "
                            "AND (status IN ('queued','retry') OR "
                            "(status='running' AND lease_expires_at>now()))"
                        ),
                        {"tid": tid},
                    )
                    result["targets"].append(
                        {
                            "tenant_id": str(tid),
                            "organization": target["organization"],
                            "database": location.database_name,
                            "placement_id": str(location.id),
                            "tenant_heads": heads,
                            "installed_products": [dict(row._mapping) for row in existing],
                            "messenger_tables_present": tables is not None,
                            "active_operations": active_operations,
                            "ready": tables is None
                            and not active_operations
                            and not any(row.product_code == "messenger" for row in existing),
                        }
                    )
        result["ready"] = all(row["ready"] for row in result["targets"])
        result["applied"] = False
        output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(
            f"Проверено размещений: {len(targets)}. Готовность: {result['ready']}. "
            "Изменения баз не выполнялись."
        )
    finally:
        await resolver.dispose()
        await dispose_core_database()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--targets", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    asyncio.run(prepare(args.targets, args.output))
