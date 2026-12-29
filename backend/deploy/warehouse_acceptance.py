"""Явная приёмка WMS на указанной локальной организации с тестовыми данными.

Запуск из backend: python -m deploy.warehouse_acceptance --tenant-id UUID
Создаёт помеченные тестовые объекты и одного участника; не очищает таблицы.
Не предназначен для production или внешних баз.
"""

import argparse
import asyncio
from decimal import Decimal
from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import UUID, uuid4

import httpx
from sqlalchemy import func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError

from app.core.config import get_settings
from app.core.database import dispose_core_database, get_core_session_factory
from app.core.security import create_access_token, hash_password
from app.core.tenant import TenantContext
from app.modules.warehouse import stock_service
from app.modules.warehouse.stock_models import (
    StockBalance,
    StockLine,
    StockMovement,
    StockReservation,
)
from app.modules.warehouse.stock_schemas import DocumentPost
from app.platform_core.database_registry.models import DatabaseCluster, TenantDatabasePlacement
from app.platform_core.database_registry.runtime import create_tenant_database_resolver
from app.platform_core.identity.models import Membership, User


async def run(tenant_id: UUID) -> None:
    settings = get_settings()
    if settings.environment != "local" or not settings.core_database_url:
        raise RuntimeError("Приёмка разрешена только в настроенном локальном Core/Tenant-контуре.")
    if make_url(settings.core_database_url).host not in {"localhost", "127.0.0.1"}:
        raise RuntimeError("Внешняя Core DB запрещена.")
    async with get_core_session_factory()() as session:
        placement = await session.scalar(
            select(TenantDatabasePlacement).where(TenantDatabasePlacement.tenant_id == tenant_id)
        )
        if placement is None:
            raise RuntimeError("Не найдено размещение указанной организации.")
        cluster = await session.get(DatabaseCluster, placement.cluster_id)
        if (
            cluster is None
            or cluster.host not in {"localhost", "127.0.0.1"}
            or cluster.port != 5434
        ):
            raise RuntimeError("Целью должен быть разрешённый локальный PostgreSQL:5434.")
        owner_id = await session.scalar(
            select(Membership.user_id).where(
                Membership.tenant_id == tenant_id,
                Membership.role_code == "owner",
                Membership.is_active.is_(True),
            )
        )
        if owner_id is None:
            raise RuntimeError("У организации нет активного владельца.")
    prefix = "WMS-CHECK-" + uuid4().hex[:10]
    headers = {
        "Authorization": "Bearer " + create_access_token(owner_id),
        "X-Tenant-ID": str(tenant_id),
    }
    resolver = create_tenant_database_resolver(settings)
    factory = await resolver.get_background_session_factory(tenant_id)
    passed: list[str] = []

    def verified(name: str) -> None:
        passed.append(name)
        print(f"OK {len(passed):02d}: {name}", flush=True)

    async with httpx.AsyncClient(
        base_url="http://127.0.0.1:8001/api/v1/", headers=headers, trust_env=False, timeout=30
    ) as client:

        async def request(
            method: str,
            url: str,
            data: dict[str, Any] | None = None,
            expected: int = 200,
            key: str | None = None,
        ) -> Any:
            response = await client.request(
                method, url, json=data, headers={"Idempotency-Key": key} if key else None
            )
            if response.status_code != expected:
                # Токены/пароли/настройки в исключение не включаются.
                error = (
                    response.json().get("error", {}).get("code", "unknown")
                    if response.headers.get("content-type", "").startswith("application/json")
                    else "non_json"
                )
                raise AssertionError(
                    f"{method} {url}: {response.status_code}, ожидалось {expected}, {error}"
                )
            return response.json() if response.content else None

        async def draft(
            kind: str, warehouse: str, product: str, amount: str, **extra: Any
        ) -> dict[str, Any]:
            result = await request(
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
            assert isinstance(result, dict)
            return result

        async def post(
            document: dict[str, Any],
            *,
            expected: int = 200,
            key: str | None = None,
            reservations: list[dict[str, str]] | None = None,
        ) -> dict[str, Any]:
            result = await request(
                "POST",
                f"warehouse/documents/{document['id']}/post",
                {"expected_version": document["version"], "reservations": reservations or []},
                expected,
                key or str(uuid4()),
            )
            assert isinstance(result, dict)
            return result

        async def reverse(document: dict[str, Any], expected: int = 200) -> dict[str, Any]:
            result = await request(
                "POST",
                f"warehouse/documents/{document['id']}/reverse",
                {"expected_version": document["version"], "reason": "Приёмка WMS"},
                expected,
                str(uuid4()),
            )
            assert isinstance(result, dict)
            return result

        async def balance(warehouse: str, product: str, hand: str, reserved: str = "0") -> None:
            data = await request(
                "GET", f"warehouse/balances?warehouse_id={warehouse}&product_id={product}"
            )
            assert len(data["items"]) == 1
            row = data["items"][0]
            assert Decimal(row["on_hand"]) == Decimal(hand), row
            assert Decimal(row["reserved"]) == Decimal(reserved), row
            assert Decimal(row["available"]) == Decimal(hand) - Decimal(reserved), row

        try:
            products = await request("GET", "organizations/current/products")
            rows = products if isinstance(products, list) else products["items"]
            wms = next(row for row in rows if row["product_code"] == "warehouse")
            assert (
                wms["version"] == "1.1.0"
                and wms["installation_status"] == "active"
                and wms["manifest_current"]
            )
            verified("WMS 1.1.0 активен после миграции")
            warehouses = [
                await request(
                    "POST",
                    "warehouse/warehouses",
                    {"code": prefix + suffix, "name": prefix + suffix},
                    201,
                )
                for suffix in ("-A", "-B", "-C")
            ]
            a, b, c = [row["id"] for row in warehouses]
            product = await request(
                "POST", "warehouse/products", {"sku": prefix, "name": prefix, "unit": "шт."}, 201
            )
            p = product["id"]
            receipt = await draft("receipt", a, p, "10")
            key = str(uuid4())
            posted, replay = await asyncio.gather(post(receipt, key=key), post(receipt, key=key))
            assert posted == replay
            await balance(a, p, "10")
            await post(receipt, expected=409)
            other = await draft("receipt", a, p, "1")
            await post(other, key=key, expected=409)
            verified("Приход, параллельный повтор одного ключа и конфликт ключей")
            edit = {
                "kind": "receipt",
                "warehouse_id": a,
                "expected_version": 1,
                "lines": [{"product_id": p, "quantity": "2"}],
            }
            edited = await request("PUT", f"warehouse/documents/{other['id']}", edit)
            assert edited["version"] == 2
            await request("PUT", f"warehouse/documents/{other['id']}", edit, 409)
            cancelled = await request(
                "POST",
                f"warehouse/documents/{other['id']}/cancel",
                {"expected_version": 2, "reason": "Приёмка отмены черновика"},
            )
            assert cancelled["status"] == "cancelled"
            await post(cancelled, expected=409)
            await balance(a, p, "10")
            verified("Редактирование и отмена черновика, конфликт версии без движений")
            reserve = await request(
                "POST",
                "warehouse/reservations",
                {"warehouse_id": a, "product_id": p, "quantity": "4"},
                201,
                str(uuid4()),
            )
            issue = await draft("issue", a, p, "3")
            issue_posted = await post(
                issue,
                reservations=[{"reservation_id": reserve["id"], "product_id": p, "quantity": "3"}],
            )
            await balance(a, p, "7", "1")
            await post(await draft("issue", a, p, "7"), expected=409)
            await reverse(posted, 409)
            verified("Собственный резерв, запрет свободного перерасхода и недоступного сторно")
            released = await request(
                "POST",
                f"warehouse/reservations/{reserve['id']}/release",
                {"quantity": "1"},
                200,
                str(uuid4()),
            )
            assert Decimal(released["remaining"]) == 0
            await reverse(issue_posted)
            await balance(a, p, "10")
            await reverse(posted)
            await balance(a, p, "0")
            await reverse(posted, 409)
            verified("Освобождение резерва, сторно расхода/прихода и запрет повторного сторно")
            await post(await draft("receipt", a, p, "20"))
            transfer = await post(await draft("transfer", a, p, "7", target_warehouse_id=b))
            await balance(a, p, "13")
            await balance(b, p, "7")
            await reverse(transfer)
            await balance(a, p, "20")
            await balance(b, p, "0")
            verified("Парное перемещение и его атомарное сторно")
            stale = await draft("adjustment", a, p, "18", comment="Пересчёт")
            await post(await draft("receipt", a, p, "1"))
            await post(stale, expected=409)
            adjustment = await post(
                await draft("adjustment", a, p, "18", comment="Обновлённый пересчёт")
            )
            await balance(a, p, "18")
            await reverse(adjustment)
            await balance(a, p, "21")
            verified("Инвентаризация, защита от устаревшего пересчёта и сторно корректировки")
            docs = [await draft("issue", a, p, "15") for _ in range(2)]
            responses = await asyncio.gather(
                *[
                    client.post(
                        f"warehouse/documents/{doc['id']}/post",
                        json={"expected_version": 1},
                        headers={"Idempotency-Key": str(uuid4())},
                    )
                    for doc in docs
                ]
            )
            assert sorted(response.status_code for response in responses) == [200, 409]
            winner = next(response.json() for response in responses if response.status_code == 200)
            await balance(a, p, "6")
            verified("Два конкурентных расхода: ровно один проведён")
            responses = await asyncio.gather(
                *[
                    client.post(
                        "warehouse/reservations",
                        json={"warehouse_id": a, "product_id": p, "quantity": "5"},
                        headers={"Idempotency-Key": str(uuid4())},
                    )
                    for _ in range(2)
                ]
            )
            assert sorted(response.status_code for response in responses) == [201, 409]
            reserve = next(response.json() for response in responses if response.status_code == 201)
            await balance(a, p, "6", "5")
            await request(
                "POST",
                f"warehouse/reservations/{reserve['id']}/release",
                {"quantity": "5"},
                200,
                str(uuid4()),
            )
            await reverse(winner)
            verified("Конкурентное резервирование не превышает доступный остаток")
            same = await draft("receipt", a, p, "2")
            responses = await asyncio.gather(
                *[
                    client.post(
                        f"warehouse/documents/{same['id']}/post",
                        json={"expected_version": 1},
                        headers={"Idempotency-Key": str(uuid4())},
                    )
                    for _ in range(2)
                ]
            )
            assert sorted(response.status_code for response in responses) == [200, 409]
            await balance(a, p, "23")
            verified("Разные ключи не позволяют провести один документ дважды")
            await post(await draft("receipt", c, p, "999999999999999999"))
            await post(await draft("transfer", a, p, "1", target_warehouse_id=c), expected=409)
            await balance(a, p, "23")
            await balance(c, p, "999999999999999999")
            verified("Ошибка второй стороны перемещения откатывает обе стороны")
            fractional = await request(
                "POST",
                "warehouse/products",
                {"sku": prefix + "-KG", "name": prefix + "-KG", "unit": "кг"},
                201,
            )
            await post(await draft("receipt", a, fractional["id"], "1.250000"))
            await balance(a, fractional["id"], "1.25")
            await request(
                "POST",
                "warehouse/documents",
                {
                    "kind": "receipt",
                    "warehouse_id": a,
                    "lines": [{"product_id": p, "quantity": "1.5"}],
                },
                409,
            )
            await request("PATCH", f"warehouse/products/{p}", {"unit": "кг"}, 409)
            unit = next(
                row for row in await request("GET", "warehouse/units") if row["label"] == "кг"
            )
            await request(
                "PUT", f"warehouse/units/{unit['id']}", {"label": "кг", "quantity_scale": 0}, 409
            )
            verified("Дробная точность и неизменяемая единица после использования")
            await request("POST", f"warehouse/warehouses/{a}/archive", expected=409)
            await request("DELETE", f"warehouse/products/{p}", expected=409)
            await request(
                "PUT",
                f"warehouse/documents/{posted['id']}",
                {
                    "kind": "receipt",
                    "warehouse_id": a,
                    "expected_version": 2,
                    "lines": [{"product_id": p, "quantity": "1"}],
                },
                409,
            )
            verified("Защита карточек с остатками и проведённых строк")
            rollback_doc = await draft("receipt", a, p, "1")
            rollback_key = str(uuid4())
            try:
                async with factory() as session:
                    with patch(
                        "app.modules.warehouse.stock_service._event",
                        AsyncMock(side_effect=RuntimeError("Проверка отката Outbox")),
                    ):
                        await stock_service.post_document(
                            session,
                            TenantContext(tenant_id, owner_id, "owner"),
                            UUID(rollback_doc["id"]),
                            DocumentPost(expected_version=1),
                            rollback_key,
                        )
            except RuntimeError as exc:
                assert str(exc) == "Проверка отката Outbox"
            else:
                raise AssertionError("Ожидалась ошибка Outbox")
            await balance(a, p, "23")
            assert (await request("GET", f"warehouse/documents/{rollback_doc['id']}"))[
                "status"
            ] == "draft"
            await post(rollback_doc, key=rollback_key)
            await balance(a, p, "24")
            verified("Ошибка Outbox откатывает документ/ledger/остатки/ключ; повтор успешен")
            async with factory() as session:
                movement = await session.scalar(
                    select(StockMovement.id)
                    .where(
                        StockMovement.tenant_id == tenant_id, StockMovement.product_id == UUID(p)
                    )
                    .limit(1)
                )
                try:
                    await session.execute(
                        text(
                            "UPDATE warehouse_stock_movements SET signed_quantity=signed_quantity "
                            "WHERE id=:id AND tenant_id=:tenant"
                        ),
                        {"id": movement, "tenant": tenant_id},
                    )
                except IntegrityError:
                    await session.rollback()
                else:
                    raise AssertionError("База разрешила изменение ledger")
                line_id = await session.scalar(
                    select(StockLine.id)
                    .where(
                        StockLine.tenant_id == tenant_id,
                        StockLine.document_id == UUID(receipt["id"]),
                    )
                    .limit(1)
                )
                try:
                    await session.execute(
                        text(
                            "UPDATE warehouse_document_lines SET quantity=quantity "
                            "WHERE id=:id AND tenant_id=:tenant"
                        ),
                        {"id": line_id, "tenant": tenant_id},
                    )
                except IntegrityError:
                    await session.rollback()
                else:
                    raise AssertionError("База разрешила изменение проведённой строки")
                try:
                    await session.execute(
                        text(
                            "INSERT INTO warehouse_stock_balances(id,tenant_id,warehouse_id,"
                            "product_id,on_hand,reserved,stock_version) "
                            "VALUES (:id,:tenant,:warehouse,:product,0,0,0)"
                        ),
                        {
                            "id": uuid4(),
                            "tenant": uuid4(),
                            "warehouse": UUID(a),
                            "product": UUID(p),
                        },
                    )
                except IntegrityError:
                    await session.rollback()
                else:
                    raise AssertionError("База разрешила ссылку на чужую организацию")
            verified("PostgreSQL защищает ledger и составные ссылки организации")
            async with get_core_session_factory()() as session:
                member_id = uuid4()
                session.add(
                    User(
                        id=member_id,
                        email=f"wms-check-{member_id.hex}@example.invalid",
                        password_hash=hash_password(uuid4().hex),
                        full_name=prefix + " участник",
                    )
                )
                await session.flush()
                session.add(Membership(tenant_id=tenant_id, user_id=member_id, role_code="member"))
                await session.commit()
            response = await client.post(
                f"warehouse/documents/{other['id']}/post",
                json={"expected_version": 1},
                headers={
                    "Authorization": "Bearer " + create_access_token(member_id),
                    "Idempotency-Key": str(uuid4()),
                },
            )
            assert response.status_code == 403
            response = await client.get(
                "warehouse/documents", headers={"X-Tenant-ID": str(uuid4())}
            )
            assert response.status_code == 403
            response = await client.get(
                "warehouse/documents", headers={"Authorization": "Bearer invalid"}
            )
            assert response.status_code == 401
            verified("HTTP: права участника, подмена организации и неверный токен")
            company = await request("POST", "companies", {"name": prefix}, 201)
            policies = await request("GET", "relationship-policies")
            original_policy = next(
                (
                    row["is_enabled"]
                    for row in policies
                    if row["relation_code"] == "warehouse.document_company"
                ),
                False,
            )
            await request(
                "PUT", "relationship-policies/warehouse.document_company", {"is_enabled": True}
            )
            try:
                await request(
                    "POST",
                    "relationships",
                    {
                        "relation_code": "warehouse.document_company",
                        "source": {
                            "product_code": "warehouse",
                            "entity_type": "document",
                            "entity_id": receipt["id"],
                        },
                        "target": {
                            "product_code": "crm",
                            "entity_type": "company",
                            "entity_id": company["id"],
                        },
                    },
                    201,
                )
                verified("Публичная межпродуктовая связь документа с компанией CRM")
            finally:
                await request(
                    "PUT",
                    "relationship-policies/warehouse.document_company",
                    {"is_enabled": original_policy},
                )
            async with factory() as session:
                balances = list(
                    await session.scalars(
                        select(StockBalance).where(
                            StockBalance.tenant_id == tenant_id,
                            StockBalance.product_id.in_([UUID(p), UUID(fractional["id"])]),
                        )
                    )
                )
                for row in balances:
                    physical = await session.scalar(
                        select(func.coalesce(func.sum(StockMovement.signed_quantity), 0)).where(
                            StockMovement.tenant_id == tenant_id,
                            StockMovement.warehouse_id == row.warehouse_id,
                            StockMovement.product_id == row.product_id,
                        )
                    )
                    reserved = await session.scalar(
                        select(func.coalesce(func.sum(StockReservation.remaining), 0)).where(
                            StockReservation.tenant_id == tenant_id,
                            StockReservation.warehouse_id == row.warehouse_id,
                            StockReservation.product_id == row.product_id,
                        )
                    )
                    assert row.on_hand == physical and row.reserved == reserved
            verified("Все проверочные проекции совпадают с движениями и резервами")
            print(f"Приёмка завершена: {len(passed)} сценариев. Метка данных: {prefix}", flush=True)
        finally:
            await resolver.dispose()
            await dispose_core_database()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenant-id", type=UUID, required=True)
    asyncio.run(run(parser.parse_args().tenant_id))
