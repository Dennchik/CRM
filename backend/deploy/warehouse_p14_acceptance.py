"""Разрешённая изолированная приёмка склада; без --execute выполняется только чтение.

Создаёт отдельную локальную организацию либо использует явно выбранную приёмочную.
Не удаляет записи. Пароли и токены существуют только в памяти и не попадают в отчёт.
"""

import argparse
import asyncio
import json
import math
import time
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from secrets import token_urlsafe
from typing import Any
from uuid import UUID, uuid4

import httpx
from sqlalchemy import select, text

from app.bootstrap.product_registry import register_builtin_products
from app.core.config import get_settings
from app.core.database import dispose_core_database, get_core_session_factory
from app.core.security import create_access_token, hash_password
from app.modules.product_registry import service as products
from app.platform_core.database_registry.models import DatabaseCluster, TenantDatabasePlacement
from app.platform_core.database_registry.runtime import create_tenant_database_resolver
from app.platform_core.identity.models import Membership, Organization, User
from deploy.warehouse_p14_preflight import (
    ISOLATED_PREFIX,
    preflight,
    require_isolated_target,
    require_local_core,
)

STOCK_TABLES = (
    "warehouses",
    "warehouse_products",
    "warehouse_units",
    "warehouse_documents",
    "warehouse_document_lines",
    "warehouse_stock_balances",
    "warehouse_stock_movements",
    "warehouse_reservations",
    "warehouse_reservation_entries",
    "warehouse_document_history",
    "product_relationships",
    "tenant_relationship_policies",
    "relationship_lifecycle_events",
)


class Acceptance:
    def __init__(self, report: Path):
        self.report = report
        self.prefix = ISOLATED_PREFIX + uuid4().hex[:10]
        self.results: dict[str, Any] = {
            "started_at": datetime.now(UTC).isoformat(),
            "prefix": self.prefix,
            "checks": [],
            "load": [],
            "fixtures": {},
        }
        self.tenant_id: UUID | None = None
        self.owner_id: UUID | None = None
        self.factory: Any = None
        self.client: Any = None
        self.latencies: list[float] = []

    def save(self) -> None:
        self.report.parent.mkdir(parents=True, exist_ok=True)
        self.report.write_text(
            json.dumps(self.results, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def verified(self, name: str) -> None:
        self.results["checks"].append(name)
        self.save()
        print(f"Проверено {len(self.results['checks'])}: {name}", flush=True)

    def headers(self, user_id: UUID | None = None, tenant_id: UUID | None = None) -> dict[str, str]:
        assert self.owner_id and self.tenant_id
        return {
            "Authorization": "Bearer " + create_access_token(user_id or self.owner_id),
            "X-Tenant-ID": str(tenant_id or self.tenant_id),
        }

    async def request(
        self,
        method: str,
        url: str,
        payload: Any = None,
        expected: int = 200,
        *,
        key: str | None = None,
        headers: dict[str, str] | None = None,
    ) -> Any:
        selected = dict(headers if headers is not None else self.headers())
        if key:
            selected["Idempotency-Key"] = key
        started = time.perf_counter()
        response = await self.client.request(method, url, json=payload, headers=selected)
        self.latencies.append(time.perf_counter() - started)
        if response.status_code != expected:
            try:
                code = response.json().get("error", {}).get("code", "unknown")
            except ValueError:
                code = "non_json"
            raise AssertionError(
                f"{method} {url}: {response.status_code}, ожидалось {expected}, {code}"
            )
        return response.json() if response.content else None

    async def placement(self, tenant_id: UUID) -> tuple[UUID, UUID]:
        async with get_core_session_factory()() as session:
            row = (
                await session.execute(
                    select(Organization, TenantDatabasePlacement, DatabaseCluster)
                    .join(
                        TenantDatabasePlacement,
                        TenantDatabasePlacement.tenant_id == Organization.id,
                    )
                    .join(DatabaseCluster, DatabaseCluster.id == TenantDatabasePlacement.cluster_id)
                    .where(Organization.id == tenant_id)
                )
            ).one()
            organization, placement, cluster = row
            require_isolated_target(organization.slug, cluster.host, cluster.port, placement.status)
            owner_id = await session.scalar(
                select(Membership.user_id).where(
                    Membership.tenant_id == tenant_id,
                    Membership.role_code == "owner",
                    Membership.is_active.is_(True),
                )
            )
            assert owner_id is not None
            return owner_id, placement.id

    async def initialize(self, selected: UUID | None) -> None:
        if selected is None:
            response = await self.client.post(
                "auth/register",
                json={
                    "organization_name": "Приёмка склада P1.4 " + self.prefix,
                    "organization_slug": self.prefix,
                    "email": self.prefix + "@example.com",
                    "password": token_urlsafe(32),
                    "full_name": "Владелец приёмочного контура",
                },
            )
            assert response.status_code == 202, f"Регистрация: {response.status_code}"
            # До завершения создания базы пользовательский список членств ещё пуст.
            async with get_core_session_factory()() as session:
                selected = await session.scalar(
                    select(Organization.id).where(Organization.slug == self.prefix)
                )
            assert selected is not None
            self.results["created_organization"] = True
            self.results["tenant_id"] = str(selected)
            self.save()
            deadline = time.monotonic() + 180
            while True:
                async with get_core_session_factory()() as session:
                    state = await session.scalar(
                        select(TenantDatabasePlacement.status).where(
                            TenantDatabasePlacement.tenant_id == selected
                        )
                    )
                if state == "ready":
                    break
                if time.monotonic() >= deadline:
                    raise RuntimeError("Создание приёмочной базы не завершилось за 180 секунд.")
                await asyncio.sleep(1)
        self.tenant_id = selected
        self.owner_id, placement_id = await self.placement(selected)
        self.results.update(
            tenant_id=str(selected), owner_id=str(self.owner_id), placement_id=str(placement_id)
        )
        self.save()
        assert (await preflight(selected))["ready"]
        self.verified("Идентичность отдельной локальной базы совпала с реестром")

    async def product(self, action: str, code: str = "warehouse", expected: int = 200) -> Any:
        return await self.request(
            "POST", f"organizations/current/products/{code}/{action}", expected=expected
        )

    async def platform(self, action: str, code: str = "warehouse", **kwargs: Any) -> None:
        tenant_id, owner_id = self.tenant_id, self.owner_id
        assert tenant_id is not None and owner_id is not None
        async with self.factory() as session:
            if action == "grant":
                await products.set_product_entitlement(
                    session,
                    tenant_id,
                    code,
                    granted=True,
                    actor_id=owner_id,
                    source="p14_acceptance",
                    **kwargs,
                )
            elif action == "revoke":
                await products.set_product_entitlement(
                    session,
                    tenant_id,
                    code,
                    granted=False,
                    actor_id=owner_id,
                    source="p14_acceptance",
                )
            elif action == "suspend":
                await products.suspend_product(session, tenant_id, code, actor_id=owner_id)
            elif action == "resume":
                await products.resume_suspended_product(session, tenant_id, code, actor_id=owner_id)
            else:
                raise ValueError("Неизвестный переход")

    async def available(self, allowed: bool, code: str = "warehouse", denied: int = 409) -> None:
        access = await self.request("GET", f"organizations/current/products/{code}/access")
        assert access["available"] is allowed, (code, access["available"])
        if code == "warehouse":
            await self.request(
                "GET", "warehouse/documents?limit=1", expected=200 if allowed else denied
            )

    async def install(self) -> None:
        catalog = await self.request("GET", "organizations/current/products")
        item = next(row for row in catalog if row["product_code"] == "warehouse")
        if item["installation_status"] is None:
            await self.available(False)
            await self.product("install", expected=403)
            await self.platform("grant")
            item = await self.product("install")
            deadline = time.monotonic() + 180
            while item["installation_status"] == "installing":
                if time.monotonic() > deadline:
                    raise RuntimeError("Установка склада не завершилась за 180 секунд.")
                await asyncio.sleep(1)
                rows = await self.request("GET", "organizations/current/products")
                item = next(row for row in rows if row["product_code"] == "warehouse")
            assert item["installation_status"] == "installed"
            await self.available(False)
            self.verified("Выдача права и установка не активировали склад автоматически")
        assert (await self.product("activate"))["installation_status"] == "active"
        await self.available(True)
        self.verified("Явная активация завершила установку складского продукта")

    async def draft(
        self, kind: str, warehouse: str, product: str, amount: str, **extra: Any
    ) -> Any:
        return await self.request(
            "POST",
            "warehouse/documents",
            {
                "kind": kind,
                "warehouse_id": warehouse,
                "lines": [{"product_id": product, "quantity": amount}],
                **extra,
            },
            201,
        )

    async def post(self, document: Any, **extra: Any) -> Any:
        return await self.request(
            "POST",
            f"warehouse/documents/{document['id']}/post",
            {
                "expected_version": document["version"],
                **extra,
            },
            key=str(uuid4()),
        )

    async def fixture(self) -> None:
        a, b = [
            await self.request(
                "POST",
                "warehouse/warehouses",
                {
                    "code": self.prefix + label,
                    "name": "Приёмочный склад " + label,
                },
                201,
            )
            for label in ("A", "B")
        ]
        p, fractional = [
            await self.request(
                "POST",
                "warehouse/products",
                {
                    "sku": self.prefix + label,
                    "name": "Приёмочный товар " + label,
                    "unit": unit,
                },
                201,
            )
            for label, unit in (("P", "шт."), ("F", "кг"))
        ]
        await self.post(await self.draft("receipt", a["id"], p["id"], "100"))
        await self.post(await self.draft("receipt", a["id"], fractional["id"], "2.5"))
        reserve = await self.request(
            "POST",
            "warehouse/reservations",
            {
                "warehouse_id": a["id"],
                "product_id": p["id"],
                "quantity": "10",
            },
            201,
            key=str(uuid4()),
        )
        issue = await self.post(
            await self.draft("issue", a["id"], p["id"], "3"),
            reservations=[
                {
                    "reservation_id": reserve["id"],
                    "product_id": p["id"],
                    "quantity": "3",
                }
            ],
        )
        await self.request(
            "POST",
            f"warehouse/reservations/{reserve['id']}/release",
            {"quantity": "1"},
            key=str(uuid4()),
        )
        await self.post(
            await self.draft("transfer", a["id"], p["id"], "2", target_warehouse_id=b["id"])
        )
        await self.post(
            await self.draft("adjustment", a["id"], p["id"], "94", comment="Контрольный пересчёт")
        )
        reverse = await self.request(
            "POST",
            f"warehouse/documents/{issue['id']}/reverse",
            {
                "expected_version": issue["version"],
                "reason": "Приёмка сторно",
            },
            key=str(uuid4()),
        )
        company = await self.request("POST", "companies", {"name": self.prefix}, 201)
        await self.request(
            "PUT", "relationship-policies/warehouse.document_company", {"is_enabled": True}
        )
        linked = await self.request(
            "POST",
            "warehouse/documents/from-crm",
            {
                "kind": "receipt",
                "warehouse_id": a["id"],
                "lines": [{"product_id": p["id"], "quantity": "1"}],
                "source": {"entity_type": "company", "entity_id": company["id"]},
            },
            201,
        )
        await self.post(linked)
        draft = await self.draft("issue", a["id"], p["id"], "1")
        self.results["fixtures"] = {
            "warehouse_a": a["id"],
            "warehouse_b": b["id"],
            "product": p["id"],
            "fractional_product": fractional["id"],
            "reserve": reserve["id"],
            "draft": draft["id"],
            "company": company["id"],
            "linked_document": linked["id"],
            "reversal": reverse["id"],
        }
        self.verified("Подготовлены документы, точные количества, резервы, история и связь")

    async def snapshot(self) -> dict[str, list[str]]:
        async with self.factory() as session:
            await session.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"))
            result = {}
            for table in STOCK_TABLES:
                # Имена таблиц берутся только из константы, значения передаются параметрами.
                rows = await session.scalars(
                    text(
                        f'SELECT row_to_json(t)::text AS snapshot FROM "{table}" t '
                        "WHERE tenant_id=:tenant ORDER BY snapshot"
                    ),
                    {"tenant": self.tenant_id},
                )
                result[table] = list(rows)
            return result

    async def lifecycle(self) -> None:
        baseline = await self.snapshot()
        self.results["snapshot_counts"] = {table: len(rows) for table, rows in baseline.items()}

        async def unchanged(label: str) -> None:
            assert await self.snapshot() == baseline, "Изменён количественный снимок: " + label
            self.verified(label + ": документы, учёт, резервы, история и связи сохранены")

        await self.product("disable")
        await self.available(False)
        await unchanged("Отключение")
        await self.product("activate")
        await self.available(True)
        await unchanged("Повторная активация")
        await self.platform("suspend")
        await self.available(False)
        await self.product("activate", expected=409)
        await unchanged("Приостановка и запрет активации организацией")
        await self.platform("resume")
        await self.available(False)
        await unchanged("Снятие приостановки без автоматической активации")
        await self.product("activate")
        await self.platform("revoke")
        await self.request("GET", "warehouse/documents?limit=1", expected=409)
        await unchanged("Отзыв права")
        await self.platform("grant")
        await self.available(False)
        await unchanged("Повторная выдача права без активации")
        await self.platform("resume")
        await self.product("activate")
        await self.available(True)
        await unchanged("Возврат после отзыва")
        await self.product("disable", code="crm", expected=409)
        await self.platform("suspend", code="crm")
        await self.available(True)
        await unchanged("Приостановка зависимых задач без выдуманной зависимости склада")
        await self.platform("resume", code="crm")
        await self.product("activate", code="crm")
        await self.platform("resume", code="tasks")
        await self.product("activate", code="tasks")
        await unchanged("Возврат обязательных зависимостей задач")

    async def roles(self) -> None:
        identities: dict[str, UUID] = {}
        async with get_core_session_factory()() as session:
            for role in ("admin", "member"):
                user = User(
                    email=f"{self.prefix}-{role}@example.com",
                    password_hash=hash_password(token_urlsafe(32)),
                    full_name="Приёмка " + role,
                )
                session.add(user)
                await session.flush()
                session.add(
                    Membership(
                        tenant_id=self.tenant_id, user_id=user.id, role_code=role, is_active=True
                    )
                )
                identities[role] = user.id
            await session.commit()
        for role, user_id in identities.items():
            headers = self.headers(user_id)
            access = await self.request(
                "GET", "organizations/current/products/warehouse/access", headers=headers
            )
            assert access["available"] and "warehouse.view" in access["permissions"]
            assert ("warehouse.document.post" in access["permissions"]) == (role == "admin")
            await self.request("GET", "warehouse/documents?limit=1", headers=headers)
        member = self.headers(identities["member"])
        draft = self.results["fixtures"]["draft"]
        await self.request(
            "POST",
            f"warehouse/documents/{draft}/post",
            {"expected_version": 1},
            403,
            key=str(uuid4()),
            headers=member,
        )
        await self.product("activate", expected=200)
        await self.request(
            "POST", "organizations/current/products/warehouse/disable", expected=403, headers=member
        )
        await self.request("GET", "warehouse/documents", expected=401, headers={})
        await self.request(
            "GET", "warehouse/documents", expected=403, headers=self.headers(tenant_id=uuid4())
        )
        async with get_core_session_factory()() as session:
            membership = await session.scalar(
                select(Membership).where(
                    Membership.tenant_id == self.tenant_id,
                    Membership.user_id == identities["member"],
                )
            )
            assert membership is not None
            membership.is_active = False
            await session.commit()
        await self.request("GET", "warehouse/documents", expected=403, headers=member)
        self.results["role_users"] = {
            role: str(identifier) for role, identifier in identities.items()
        }
        self.verified("Владелец, администратор, участник, неактивное членство и чужой контекст")

    async def balance(self, warehouse: str, product: str) -> Any:
        data = await self.request(
            "GET", f"warehouse/balances?warehouse_id={warehouse}&product_id={product}"
        )
        assert len(data["items"]) == 1
        return data["items"][0]

    async def load(self) -> None:
        a, b = (self.results["fixtures"][key] for key in ("warehouse_a", "warehouse_b"))
        product = await self.request(
            "POST",
            "warehouse/products",
            {
                "sku": self.prefix + "-LOAD",
                "name": "Нагрузочный товар",
                "unit": "шт.",
            },
            201,
        )
        p = product["id"]
        semaphore = asyncio.Semaphore(8)

        async def receipt(_: int) -> None:
            async with semaphore:
                await self.post(await self.draft("receipt", a, p, "1"))

        self.latencies.clear()
        started = time.perf_counter()
        # 40 созданий и 40 проведений: всего 80 команд в согласованном сценарии.
        await asyncio.gather(*(receipt(index) for index in range(40)))
        elapsed = time.perf_counter() - started
        assert Decimal((await self.balance(a, p))["on_hand"]) == 40
        timings = sorted(self.latencies[:80])
        self.results["load"].append(
            {
                "case": "receipts",
                "concurrency": 8,
                "commands": 80,
                "seconds": round(elapsed, 3),
                "latency_p95_seconds": round(timings[math.ceil(0.95 * len(timings)) - 1], 3),
            }
        )
        self.verified("8 исполнителей и 80 команд: 40 созданных и проведённых приходов без потерь")
        docs = [await self.draft("issue", a, p, "10") for _ in range(8)]

        async def issue(document: Any) -> int:
            response = await self.client.post(
                f"warehouse/documents/{document['id']}/post",
                json={"expected_version": 1},
                headers={**self.headers(), "Idempotency-Key": str(uuid4())},
            )
            return int(response.status_code)

        states = await asyncio.gather(*(issue(doc) for doc in docs))
        assert sorted(states) == [200] * 4 + [409] * 4, states
        assert Decimal((await self.balance(a, p))["on_hand"]) == 0
        self.verified("8 конкурентных расходов: четыре успеха, четыре штатных отказа, остаток ноль")
        same = await self.draft("receipt", a, p, "8")
        key = str(uuid4())
        responses = await asyncio.gather(
            *(
                self.request(
                    "POST",
                    f"warehouse/documents/{same['id']}/post",
                    {"expected_version": 1},
                    key=key,
                )
                for _ in range(8)
            )
        )
        assert len({row["id"] for row in responses}) == 1
        assert Decimal((await self.balance(a, p))["on_hand"]) == 8
        self.verified("8 повторов одного ключа создали единственное движение")
        adjustment = await self.draft("adjustment", a, p, "7", comment="Устаревший пересчёт")
        await self.post(await self.draft("receipt", a, p, "1"))
        await self.request(
            "POST",
            f"warehouse/documents/{adjustment['id']}/post",
            {"expected_version": 1},
            409,
            key=str(uuid4()),
        )
        self.verified("Устаревший пересчёт не затёрл последующий приход")
        await self.post(await self.draft("transfer", a, p, "4", target_warehouse_id=b))
        forwards = [
            await self.draft("transfer", a, p, "1", target_warehouse_id=b) for _ in range(4)
        ]
        backwards = [
            await self.draft("transfer", b, p, "1", target_warehouse_id=a) for _ in range(4)
        ]
        await asyncio.gather(*(self.post(doc) for doc in forwards + backwards))
        assert Decimal((await self.balance(a, p))["on_hand"]) == 5
        assert Decimal((await self.balance(b, p))["on_hand"]) == 4
        self.verified("8 встречных перемещений сохранили общую сумму без взаимной блокировки")
        self.results["fixtures"]["load_product"] = p

    async def reconcile(self) -> None:
        async with self.factory() as session:
            balances = (
                await session.execute(
                    text(
                        "SELECT warehouse_id, product_id, on_hand, reserved "
                        "FROM warehouse_stock_balances "
                        "WHERE tenant_id=:tenant"
                    ),
                    {"tenant": self.tenant_id},
                )
            ).all()
            for row in balances:
                scope = {
                    "tenant": self.tenant_id,
                    "warehouse": row.warehouse_id,
                    "product": row.product_id,
                }
                physical = await session.scalar(
                    text(
                        "SELECT coalesce(sum(signed_quantity),0) FROM warehouse_stock_movements "
                        "WHERE tenant_id=:tenant AND warehouse_id=:warehouse "
                        "AND product_id=:product"
                    ),
                    scope,
                )
                reserved = await session.scalar(
                    text(
                        "SELECT coalesce(sum(remaining),0) FROM warehouse_reservations "
                        "WHERE tenant_id=:tenant AND warehouse_id=:warehouse "
                        "AND product_id=:product"
                    ),
                    scope,
                )
                assert row.on_hand == physical and row.reserved == reserved
                history = await session.scalar(
                    text(
                        "SELECT coalesce(sum(CASE WHEN e.kind='created' THEN e.quantity "
                        "ELSE -e.quantity END),0) FROM warehouse_reservation_entries e "
                        "JOIN warehouse_reservations r ON r.tenant_id=e.tenant_id "
                        "AND r.id=e.reservation_id WHERE r.tenant_id=:tenant "
                        "AND r.warehouse_id=:warehouse AND r.product_id=:product"
                    ),
                    scope,
                )
                assert row.reserved == history
                assert row.on_hand >= row.reserved >= 0
        self.verified("Все остатки организации совпали с точными суммами движений и резервов")


async def run(args: Any) -> None:
    settings = get_settings()
    require_local_core(settings.environment, settings.core_database_url)
    register_builtin_products()
    if not args.execute:
        print(json.dumps(await preflight(args.tenant_id), ensure_ascii=False))
        return
    acceptance = Acceptance(args.report)
    resolver = create_tenant_database_resolver(settings)
    try:
        async with httpx.AsyncClient(
            base_url="http://127.0.0.1:8001/api/v1/", trust_env=False, timeout=60
        ) as client:
            acceptance.client = client
            await acceptance.initialize(args.tenant_id)
            assert acceptance.tenant_id is not None
            acceptance.factory = await resolver.get_background_session_factory(acceptance.tenant_id)
            await acceptance.install()
            await acceptance.fixture()
            await acceptance.lifecycle()
            await acceptance.roles()
            await acceptance.load()
            await acceptance.reconcile()
            acceptance.results["status"] = "passed"
    except Exception as error:
        acceptance.results["status"] = "failed"
        acceptance.results["failure"] = (
            str(error) if isinstance(error, AssertionError) else type(error).__name__
        )
        raise
    finally:
        acceptance.results["finished_at"] = datetime.now(UTC).isoformat()
        acceptance.save()
        await resolver.dispose()


async def execute(args: Any) -> None:
    try:
        await run(args)
    finally:
        await dispose_core_database()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--tenant-id", type=UUID)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    if args.report.exists():
        parser.error("Для нового прогона нужен отдельный файл отчёта.")
    try:
        asyncio.run(execute(args))
    except Exception as error:
        raise SystemExit("Приёмка остановлена: " + type(error).__name__) from None


if __name__ == "__main__":
    main()
