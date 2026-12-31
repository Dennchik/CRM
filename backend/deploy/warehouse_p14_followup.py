"""Дополнительная приёмка только ранее проверенной отдельной организации."""

import argparse
import asyncio
import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import httpx
from sqlalchemy import select

from app.bootstrap.product_registry import register_builtin_products
from app.core.config import get_settings
from app.core.database import dispose_core_database, get_core_session_factory
from app.platform_core.database_registry.runtime import create_tenant_database_resolver
from app.platform_core.identity.models import Membership, User
from deploy.warehouse_p14_acceptance import Acceptance
from deploy.warehouse_p14_preflight import require_local_core


class Followup(Acceptance):
    async def relations_and_denials(self) -> None:
        fixtures = self.results["fixtures"]
        pipelines = await self.request("GET", "pipelines")
        stage = pipelines["items"][0]["stages"][0]["id"]
        deal = await self.request(
            "POST",
            "deals",
            {
                "title": self.prefix + " — связанная сделка",
                "stage_id": stage,
                "company_id": fixtures["company"],
            },
            201,
        )
        await self.request(
            "PUT", "relationship-policies/warehouse.document_deal", {"is_enabled": True}
        )
        await self.request(
            "POST",
            "warehouse/documents/from-crm",
            {
                "kind": "receipt",
                "warehouse_id": fixtures["warehouse_a"],
                "lines": [{"product_id": fixtures["product"], "quantity": "1"}],
                "source": {"entity_type": "deal", "entity_id": deal["id"]},
            },
            201,
        )
        baseline = await self.snapshot()
        for action in ("suspend", "resume"):
            await self.platform(action)
            assert await self.snapshot() == baseline
        await self.product("activate")
        self.verified(
            "Снимок документов, резервов, истории и связей с компанией и сделкой сохранён"
        )
        query = (
            "relationships?product_code=crm&entity_type=company"
            "&relation_code=warehouse.document_company&entity_id=" + fixtures["company"]
        )
        visible = await self.request("GET", query)
        assert visible["total"] == 1
        await self.request(
            "PUT", "relationship-policies/warehouse.document_company", {"is_enabled": False}
        )
        assert (await self.request("GET", query))["total"] == 0
        changed = await self.snapshot()
        for table in baseline:
            if table != "tenant_relationship_policies":
                assert changed[table] == baseline[table], table
        await self.request(
            "PUT", "relationship-policies/warehouse.document_company", {"is_enabled": True}
        )
        assert (await self.request("GET", query))["total"] == 1
        # Изменение политики обновляет её служебные поля, но не предметные данные.
        baseline = await self.snapshot()
        await self.platform("suspend")
        assert (await self.request("GET", query))["total"] == 0
        assert await self.snapshot() == baseline
        await self.platform("resume")
        await self.product("activate")
        assert (await self.request("GET", query))["total"] == 1
        self.verified("Отключение политики и стороны связи скрывает отношение без удаления")

        async with get_core_session_factory()() as session:
            user = await session.scalar(
                select(User).where(User.email == "admin-alexandr@example.com")
            )
            assert user is not None
            member = await session.scalar(
                select(Membership)
                .where(Membership.tenant_id == self.tenant_id, Membership.user_id == user.id)
                .with_for_update()
            )
            assert member and member.role_code == "admin"
            member.role_code = "member"
            await session.commit()
        headers = self.headers(user.id)
        try:
            await self.request(
                "POST",
                f"warehouse/documents/{fixtures['draft']}/post",
                {"expected_version": 1},
                403,
                key=str(uuid4()),
                headers=headers,
            )
            await self.request(
                "POST",
                f"warehouse/documents/{fixtures['linked_document']}/reverse",
                {"expected_version": 2, "reason": "Проверка прав"},
                403,
                key=str(uuid4()),
                headers=headers,
            )
            await self.request(
                "POST",
                "warehouse/reservations",
                {
                    "warehouse_id": fixtures["warehouse_a"],
                    "product_id": fixtures["product"],
                    "quantity": "1",
                },
                403,
                key=str(uuid4()),
                headers=headers,
            )
            assert await self.snapshot() == baseline
        finally:
            async with get_core_session_factory()() as session:
                member = await session.scalar(
                    select(Membership)
                    .where(Membership.tenant_id == self.tenant_id, Membership.user_id == user.id)
                    .with_for_update()
                )
                assert member is not None
                member.role_code = "admin"
                await session.commit()
        # Даже корректный запрос владельца не проходит через выключенный продукт.
        await self.product("disable")
        try:
            for url, payload in (
                (
                    "warehouse/documents",
                    {
                        "kind": "receipt",
                        "warehouse_id": fixtures["warehouse_a"],
                        "lines": [{"product_id": fixtures["product"], "quantity": "1"}],
                    },
                ),
                (f"warehouse/documents/{fixtures['draft']}/post", {"expected_version": 1}),
                (
                    f"warehouse/documents/{fixtures['linked_document']}/reverse",
                    {"expected_version": 2, "reason": "Проверка отключения"},
                ),
                (
                    "warehouse/reservations",
                    {
                        "warehouse_id": fixtures["warehouse_a"],
                        "product_id": fixtures["product"],
                        "quantity": "1",
                    },
                ),
            ):
                await self.request("POST", url, payload, 409, key=str(uuid4()))
            assert await self.snapshot() == baseline
        finally:
            await self.product("activate")
        self.verified(
            "Сервер отклонил проведение, сторно и резерв участника; "
            "выключенный продукт отклонил записи владельца"
        )

    async def control(self, action: str) -> None:
        baseline = await self.snapshot()
        if action in {"member", "admin", "cleanup"}:
            async with get_core_session_factory()() as session:
                user = await session.scalar(
                    select(User).where(User.email == "admin-alexandr@example.com")
                )
                assert user is not None
                member = await session.scalar(
                    select(Membership)
                    .where(Membership.tenant_id == self.tenant_id, Membership.user_id == user.id)
                    .with_for_update()
                )
                assert member is not None and member.role_code != "owner"
                if action == "cleanup":
                    member.is_active = False
                else:
                    member.role_code = action
                await session.commit()
        elif action == "disabled":
            await self.product("disable")
        elif action in {"suspended", "revoked"}:
            await self.platform("suspend" if action == "suspended" else "revoke")
        elif action in {"expired", "future"}:
            await self.platform(
                "grant",
                valid_until=datetime.now(UTC) - timedelta(minutes=1)
                if action == "expired"
                else None,
                valid_from=datetime.now(UTC) + timedelta(days=1) if action == "future" else None,
            )
        elif action == "restore":
            await self.platform("grant")
            catalog = await self.request("GET", "organizations/current/products")
            item = next(row for row in catalog if row["product_code"] == "warehouse")
            if item["installation_status"] == "suspended":
                await self.platform("resume")
            await self.product("activate")
            await self.available(True)
        else:
            raise ValueError("Неизвестный переход")
        assert await self.snapshot() == baseline
        self.verified("Подготовлено состояние для браузера, снимок сохранён: " + action)

    async def concurrent_edges(self) -> None:
        a = self.results["fixtures"]["warehouse_a"]
        product = await self.request(
            "POST",
            "warehouse/products",
            {"sku": self.prefix + "-race", "name": "Приёмка резервирования", "unit": "шт."},
            201,
        )
        p = product["id"]
        await self.post(await self.draft("receipt", a, p, "10"))
        issues = [await self.draft("issue", a, p, "2") for _ in range(4)]

        async def reserve() -> int:
            response = await self.client.post(
                "warehouse/reservations",
                json={"warehouse_id": a, "product_id": p, "quantity": "2"},
                headers={**self.headers(), "Idempotency-Key": str(uuid4())},
            )
            assert response.status_code in (201, 409), response.status_code
            return int(response.status_code)

        async def issue(document: Any) -> int:
            response = await self.client.post(
                f"warehouse/documents/{document['id']}/post",
                json={"expected_version": document["version"]},
                headers={**self.headers(), "Idempotency-Key": str(uuid4())},
            )
            assert response.status_code in (200, 409), response.status_code
            return int(response.status_code)

        outcomes = await asyncio.gather(*(reserve() for _ in range(4)), *(issue(d) for d in issues))
        balance = await self.balance(a, p)
        assert Decimal(balance["on_hand"]) == 10 - 2 * outcomes[4:].count(200)
        assert Decimal(balance["reserved"]) == 2 * outcomes[:4].count(201)
        assert outcomes.count(201) + outcomes.count(200) == 5
        self.results["reservation_race"] = outcomes
        self.verified("8 одновременных резервов и расходов сохранили доступное количество")

        # У каждого товара собственный остаток; запросы не должны смешивать пары.
        independent = [
            await self.request(
                "POST",
                "warehouse/products",
                {
                    "sku": self.prefix + f"-pair-{i}",
                    "name": f"Независимый товар {i}",
                    "unit": "шт.",
                },
                201,
            )
            for i in range(8)
        ]
        documents = [
            await self.draft("receipt", a, item["id"], str(i + 1))
            for i, item in enumerate(independent)
        ]
        await asyncio.gather(*(self.post(document) for document in documents))
        for i, item in enumerate(independent):
            assert Decimal((await self.balance(a, item["id"]))["on_hand"]) == i + 1
        self.verified("8 независимых пар склада и товара не смешали остатки")

        # Возможны оба порядка: проведение до отключения либо отказ после него.
        documents = [await self.draft("issue", a, independent[-1]["id"], "1") for _ in range(8)]
        baseline = await self.balance(a, independent[-1]["id"])
        outcomes_with_disable = await asyncio.gather(
            self.product("disable"), *(issue(document) for document in documents)
        )
        await self.available(False)
        await self.product("activate")
        succeeded = outcomes_with_disable[1:].count(200)
        current = await self.balance(a, independent[-1]["id"])
        assert Decimal(current["on_hand"]) == Decimal(baseline["on_hand"]) - succeeded
        for document, status in zip(documents, outcomes_with_disable[1:], strict=True):
            actual = await self.request("GET", f"warehouse/documents/{document['id']}")
            assert actual["status"] == ("posted" if status == 200 else "draft")
        self.results["disable_race"] = outcomes_with_disable[1:]
        self.verified("Проведение на границе отключения завершилось целиком либо отклонено")

    async def entitlement_edges(self) -> None:
        baseline = await self.snapshot()
        for label, dates in (
            ("истёкшее", {"valid_until": datetime.now(UTC) - timedelta(minutes=1)}),
            ("ещё не действующее", {"valid_from": datetime.now(UTC) + timedelta(days=1)}),
        ):
            await self.platform(
                "grant", valid_from=dates.get("valid_from"), valid_until=dates.get("valid_until")
            )
            await self.available(False, denied=403)
            assert await self.snapshot() == baseline
            await self.platform("grant")
            access = await self.request("GET", "organizations/current/products/warehouse/access")
            assert not access["available"], (
                "Возобновление права автоматически открыло доступ: " + label
            )
            await self.platform("resume")
            await self.available(False)
            await self.product("activate")
            await self.available(True)
            assert await self.snapshot() == baseline
            self.verified(
                "Право " + label + ": отказ, повторная выдача, отдельная активация, снимок сохранён"
            )


async def run(args: Any) -> None:
    settings = get_settings()
    require_local_core(settings.environment, settings.core_database_url)
    register_builtin_products()
    baseline = json.loads(args.baseline.read_text(encoding="utf-8"))
    assert baseline["status"] == "passed"
    acceptance = Followup(args.report)
    acceptance.results["fixtures"] = baseline["fixtures"]
    acceptance.results["baseline"] = args.baseline.name
    resolver = create_tenant_database_resolver(settings)
    try:
        async with httpx.AsyncClient(
            base_url="http://127.0.0.1:8001/api/v1/",
            trust_env=False,
            timeout=60,
        ) as client:
            acceptance.client = client
            await acceptance.initialize(UUID(baseline["tenant_id"]))
            assert acceptance.tenant_id is not None
            acceptance.factory = await resolver.get_background_session_factory(acceptance.tenant_id)
            if args.relations_only:
                await acceptance.relations_and_denials()
            elif args.control:
                await acceptance.control(args.control)
            elif args.entitlement_only:
                await acceptance.entitlement_edges()
            else:
                await acceptance.concurrent_edges()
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
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--entitlement-only", action="store_true")
    parser.add_argument("--relations-only", action="store_true")
    parser.add_argument(
        "--control",
        choices=[
            "disabled",
            "suspended",
            "revoked",
            "expired",
            "future",
            "restore",
            "member",
            "admin",
            "cleanup",
        ],
    )
    args = parser.parse_args()
    if args.report.exists():
        parser.error("Нужен новый файл отчёта.")
    try:
        asyncio.run(execute(args))
    except Exception as error:
        raise SystemExit("Приёмка остановлена: " + type(error).__name__) from None


if __name__ == "__main__":
    main()
