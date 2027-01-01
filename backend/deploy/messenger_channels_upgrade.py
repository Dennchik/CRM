"""Согласованное обновление мессенджера для закрытых каналов через фоновый исполнитель."""

import argparse
import asyncio
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import select, text

from app.bootstrap.product_registry import register_builtin_products
from app.core.config import get_settings
from app.core.database import dispose_core_database, get_core_engine, get_core_session_factory
from app.modules.product_registry import service
from app.platform_core.database_registry.models import (
    DatabaseCluster,
    TenantDatabaseIdentity,
    TenantDatabasePlacement,
)
from app.platform_core.database_registry.runtime import create_tenant_database_resolver
from app.platform_core.identity.models import Membership, User
from app.platform_core.product_registry.manifests import MESSENGER_MANIFEST
from app.platform_core.product_registry.registry import manifest_digest


async def apply(plan_path: Path, output: Path, confirmed: bool) -> None:
    if not confirmed:
        raise ValueError("Требуется отдельное разрешение пользователя и --approved.")
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    if not plan["ready"] or len(plan["targets"]) != 8:
        raise ValueError("План не готов.")
    if plan["manifest_digest"] != manifest_digest(MESSENGER_MANIFEST):
        raise ValueError("Декларация продукта изменилась после подготовки плана.")
    migration = Path("migrations_tenant/versions") / plan["source_file"]
    if hashlib.sha256(migration.read_bytes()).hexdigest() != plan["source_checksum"]:
        raise ValueError("Файл миграции изменился.")
    register_builtin_products()
    url = get_core_engine().url
    if url.host not in {"localhost", "127.0.0.1"} or url.port != 5434:
        raise ValueError("Разрешён только локальный сервер на порту 5434.")
    async with get_core_session_factory()() as core:
        await core.execute(text("SET TRANSACTION READ ONLY"))
        for target in plan["targets"]:
            placement, cluster = (
                await core.execute(
                    select(TenantDatabasePlacement, DatabaseCluster)
                    .join(DatabaseCluster, DatabaseCluster.id == TenantDatabasePlacement.cluster_id)
                    .where(TenantDatabasePlacement.tenant_id == UUID(target["tenant_id"]))
                )
            ).one()
            if (
                cluster.host not in {"localhost", "127.0.0.1"}
                or cluster.port != 5434
                or placement.status != "ready"
                or str(placement.id) != target["placement_id"]
                or placement.database_name != target["database"]
            ):
                raise ValueError("Локальное размещение не соответствует согласованному плану.")
    result: dict[str, Any] = {
        "started_at": datetime.now(UTC).isoformat(),
        "product_code": "messenger",
        "version": "1.1.0",
        "revision": "messenger_0002",
        "targets": [],
    }

    def save() -> None:
        output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    resolver = create_tenant_database_resolver(get_settings())
    try:
        for target in plan["targets"]:
            tid = UUID(target["tenant_id"])
            pid = UUID(target["placement_id"])
            factory = await resolver.get_background_session_factory(tid)
            async with get_core_session_factory()() as core, factory() as tenant:
                marker = await tenant.get(TenantDatabaseIdentity, 1)
                if marker is None or marker.tenant_id != tid or marker.placement_id != pid:
                    raise ValueError("Маркер базы не соответствует плану.")
                actual = await tenant.scalar(text("SELECT current_database()"))
                if actual != target["database"]:
                    raise ValueError("Изменилось имя базы.")
                actor = await core.scalar(
                    select(User.id)
                    .join(Membership, Membership.user_id == User.id)
                    .where(
                        Membership.tenant_id == tid,
                        Membership.role_code == "owner",
                        Membership.is_active.is_(True),
                        User.is_active.is_(True),
                    )
                )
                if actor is None:
                    raise ValueError("Не найден действующий владелец организации.")
                old = (
                    await tenant.execute(
                        text(
                            "SELECT product_code,manifest_version,status FROM "
                            "tenant_product_installations ORDER BY product_code"
                        )
                    )
                ).all()
                installed = next((row for row in old if row.product_code == "messenger"), None)
                if (
                    installed is None
                    or installed.manifest_version != "1.0.0"
                    or installed.status != "active"
                ):
                    raise ValueError("Ожидается действующий мессенджер 1.0.0.")
                old = [row for row in old if row.product_code != "messenger"]
                before_heads = list(
                    await tenant.scalars(
                        text("SELECT version_num FROM alembic_version_tenant ORDER BY version_num")
                    )
                )
                before_counts = {}
                for table in (
                    "tasks",
                    "projects",
                    "task_timeline_entries",
                    "project_timeline_entries",
                    "warehouse_documents",
                    "messenger_chats",
                    "messenger_chat_members",
                    "messenger_chat_entries",
                ):
                    if await tenant.scalar(
                        text("SELECT to_regclass(:name)"), {"name": f"public.{table}"}
                    ):
                        before_counts[table] = await tenant.scalar(
                            text(f'SELECT count(*) FROM "{table}"')
                        )
                await service.upgrade_product(tenant, core, tid, actor, "messenger")
                item = {
                    "tenant_id": str(tid),
                    "database": actual,
                    "actor_id": str(actor),
                    "before_heads": before_heads,
                    "before_products": [dict(row._mapping) for row in old],
                    "before_counts": before_counts,
                    "status": "queued",
                }
                result["targets"].append(item)
                save()
            for _attempt in range(120):
                async with factory() as tenant:
                    status = await tenant.scalar(
                        text(
                            "SELECT status FROM tenant_product_installations WHERE tenant_id=:tid "
                            "AND product_code='messenger'"
                        ),
                        {"tid": tid},
                    )
                    if status == "active":
                        break
                    if status != "installing":
                        raise ValueError(f"Неожиданный статус установки: {status}")
                await asyncio.sleep(1)
            else:
                raise TimeoutError("Фоновая установка не завершилась за две минуты.")
            async with factory() as tenant:
                heads = list(
                    await tenant.scalars(
                        text("SELECT version_num FROM alembic_version_tenant ORDER BY version_num")
                    )
                )
                assert "messenger_0002" in heads and (
                    set(before_heads) - {"messenger_0001"}
                ) <= set(heads)
                products = (
                    await tenant.execute(
                        text(
                            "SELECT product_code,manifest_version,status FROM "
                            "tenant_product_installations ORDER BY product_code"
                        )
                    )
                ).all()
                assert [
                    dict(row._mapping) for row in products if row.product_code != "messenger"
                ] == item["before_products"]
                counts = {
                    table: await tenant.scalar(text(f'SELECT count(*) FROM "{table}"'))
                    for table in before_counts
                }
                assert counts == before_counts
                count_new = await tenant.scalar(text("SELECT count(*) FROM messenger_chats"))
                assert count_new == before_counts["messenger_chats"]
                item.update(
                    status="active",
                    after_heads=heads,
                    existing_counts_unchanged=True,
                    existing_products_unchanged=True,
                    existing_chat_count=count_new,
                )
                save()
                print(
                    f"Обновлено: {len(result['targets'])}/8, прежние данные сохранены.", flush=True
                )
        result["completed_at"] = datetime.now(UTC).isoformat()
        result["passed"] = True
        save()
    except Exception as error:
        result["passed"] = False
        result["error_type"] = type(error).__name__
        save()
        raise
    finally:
        await resolver.dispose()
        await dispose_core_database()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--approved", action="store_true")
    args = parser.parse_args()
    asyncio.run(apply(args.plan, args.output, args.approved))
