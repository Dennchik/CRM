"""Прикладные команды WMS: одна транзакция на документ, проекции и Outbox."""

import asyncio
import hashlib
import json
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from decimal import Decimal
from functools import wraps
from typing import Any, ParamSpec, TypeVar
from uuid import UUID, uuid4

from sqlalchemy import case, delete, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenant import TenantContext
from app.modules.audit import service as audit
from app.modules.events.service import publish_event
from app.modules.warehouse.domain import ZERO, StockError, after_issue, checked_balance, quantity
from app.modules.warehouse.events import publish_document_change
from app.modules.warehouse.models import Warehouse, WarehouseProduct
from app.modules.warehouse.stock_models import (
    ReservationEntry,
    StockBalance,
    StockCommand,
    StockDocument,
    StockHistory,
    StockLine,
    StockMovement,
    StockReservation,
    StockUnit,
)
from app.modules.warehouse.stock_schemas import (
    DocumentCreate,
    DocumentEdit,
    DocumentFromCrmCreate,
    DocumentPost,
    QuantityCommand,
    ReasonCommand,
    ReserveCreate,
    UnitCreate,
)

P = ParamSpec("P")
T = TypeVar("T")


def transactional[**P, T](function: Callable[P, Awaitable[T]]) -> Callable[P, Awaitable[T]]:
    @wraps(function)
    async def wrapped(*args: P.args, **kwargs: P.kwargs) -> T:
        session = args[0]
        assert isinstance(session, AsyncSession)
        for attempt in range(3):
            try:
                result = await function(*args, **kwargs)
                await session.commit()
                return result
            except DBAPIError as exc:
                await session.rollback()
                original = exc.orig
                code = getattr(original, "sqlstate", None) or getattr(original, "pgcode", None)
                if code not in {"40001", "40P01", "55P03"}:
                    raise
                if attempt == 2:
                    raise StockError(
                        "stock_busy", "Операция занята. Повторите с тем же ключом."
                    ) from None
                await asyncio.sleep(0.03 * (attempt + 1))
            except BaseException:
                await session.rollback()
                raise
        raise AssertionError("Недостижимая ветвь")

    return wrapped


async def _get[T](
    session: AsyncSession, model: type[T], tenant_id: UUID, entity_id: UUID, *, lock: bool = False
) -> T:
    statement = select(model).where(model.tenant_id == tenant_id, model.id == entity_id)  # type: ignore[attr-defined]
    if lock:
        statement = statement.with_for_update()
    item = await session.scalar(statement.execution_options(populate_existing=True))
    if item is None:
        raise StockError("stock_not_found", "Складской объект не найден.")
    return item


async def _command(
    session: AsyncSession, context: TenantContext, command: str, key: str, body: dict[str, Any]
) -> StockCommand:
    if not key.strip() or len(key) > 128:
        raise StockError(
            "invalid_idempotency_key", "Укажите ключ запроса длиной от 1 до 128 символов."
        )
    fingerprint = hashlib.sha256(
        json.dumps(body, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    values = dict(tenant_id=context.tenant_id, actor_id=context.user_id, command=command, key=key)
    await session.execute(
        insert(StockCommand)
        .values(id=uuid4(), fingerprint=fingerprint, **values)
        .on_conflict_do_nothing()
    )
    item = await session.scalar(
        select(StockCommand)
        .filter_by(**values)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    assert item is not None
    if item.fingerprint != fingerprint:
        raise StockError("idempotency_conflict", "Ключ уже использован для другой команды.")
    return item


async def _endpoints(
    session: AsyncSession,
    tenant_id: UUID,
    warehouses: set[UUID],
    products: set[UUID],
    *,
    allow_archived: bool = False,
    extra_units: set[UUID] | None = None,
) -> dict[UUID, tuple[WarehouseProduct, StockUnit]]:
    # Сначала читаем ссылки, затем блокируем единицы → склады → товары.
    unit_ids = set(
        await session.scalars(
            select(WarehouseProduct.unit_id).where(
                WarehouseProduct.tenant_id == tenant_id, WarehouseProduct.id.in_(products)
            )
        )
    )
    unit_ids |= extra_units or set()
    units = {
        unit_id: await _get(session, StockUnit, tenant_id, unit_id, lock=True)
        for unit_id in sorted(unit_ids)
    }
    for warehouse_id in sorted(warehouses):
        warehouse = await _get(session, Warehouse, tenant_id, warehouse_id, lock=True)
        if warehouse.archived_at is not None and not allow_archived:
            raise StockError("stock_archived", "Склад находится в архиве.")
    result = {}
    for product_id in sorted(products):
        product = await _get(session, WarehouseProduct, tenant_id, product_id, lock=True)
        if product.unit_id not in units:
            raise StockError(
                "stock_version_conflict", "Единица товара изменилась. Повторите запрос."
            )
        if product.archived_at is not None and not allow_archived:
            raise StockError("stock_archived", "Товар находится в архиве.")
        result[product_id] = product, units[product.unit_id]
    return result


async def _balances(
    session: AsyncSession, tenant_id: UUID, pairs: set[tuple[UUID, UUID]]
) -> dict[tuple[UUID, UUID], StockBalance]:
    result = {}
    for warehouse_id, product_id in sorted(pairs):
        values = dict(tenant_id=tenant_id, warehouse_id=warehouse_id, product_id=product_id)
        await session.execute(
            insert(StockBalance)
            .values(id=uuid4(), on_hand=0, reserved=0, stock_version=0, **values)
            .on_conflict_do_nothing()
        )
        balance = await session.scalar(
            select(StockBalance)
            .filter_by(**values)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        assert balance is not None
        physical = await session.scalar(
            select(func.coalesce(func.sum(StockMovement.signed_quantity), 0)).where(
                StockMovement.tenant_id == tenant_id,
                StockMovement.warehouse_id == warehouse_id,
                StockMovement.product_id == product_id,
            )
        )
        reserved = await session.scalar(
            select(func.coalesce(func.sum(StockReservation.remaining), 0)).where(
                StockReservation.tenant_id == tenant_id,
                StockReservation.warehouse_id == warehouse_id,
                StockReservation.product_id == product_id,
            )
        )
        reserved_history = await session.scalar(
            select(
                func.coalesce(
                    func.sum(
                        case(
                            (ReservationEntry.kind == "created", ReservationEntry.quantity),
                            else_=-ReservationEntry.quantity,
                        )
                    ),
                    0,
                )
            )
            .join(
                StockReservation,
                (StockReservation.tenant_id == ReservationEntry.tenant_id)
                & (StockReservation.id == ReservationEntry.reservation_id),
            )
            .where(
                StockReservation.tenant_id == tenant_id,
                StockReservation.warehouse_id == warehouse_id,
                StockReservation.product_id == product_id,
            )
        )
        if (
            physical != balance.on_hand
            or reserved != balance.reserved
            or reserved_history != reserved
        ):
            raise StockError(
                "stock_projection_mismatch",
                "Остаток не согласован с журналом. Операция заблокирована.",
            )
        result[(warehouse_id, product_id)] = balance
    return result


async def _record(
    session: AsyncSession,
    context: TenantContext,
    action: str,
    entity_id: UUID,
    details: dict[str, Any],
    *,
    document: bool = False,
) -> None:
    if document:
        session.add(
            StockHistory(
                tenant_id=context.tenant_id,
                document_id=entity_id,
                actor_id=context.user_id,
                action=action,
                details=details,
            )
        )
    await audit.record(
        session,
        f"warehouse.{action}",
        actor_id=context.user_id,
        tenant_id=context.tenant_id,
        details={"entity_id": str(entity_id), **details},
    )


async def _event(
    session: AsyncSession, context: TenantContext, event: str, entity_id: UUID
) -> None:
    await publish_event(
        session,
        event_type=f"warehouse.{event}.v1",
        producer="warehouse",
        tenant_id=context.tenant_id,
        payload={"entity_id": str(entity_id)},
    )


async def document_result(
    session: AsyncSession,
    document: StockDocument,
    *,
    lines: list[StockLine] | None = None,
    warehouse_names: dict[UUID, str] | None = None,
) -> dict[str, Any]:
    if lines is None:
        lines = list(
            await session.scalars(
                select(StockLine)
                .where(
                    StockLine.tenant_id == document.tenant_id, StockLine.document_id == document.id
                )
                .order_by(StockLine.line_no)
            )
        )
    if warehouse_names is None:
        warehouse_names = dict(
            (
                await session.execute(
                    select(Warehouse.id, Warehouse.name).where(
                        Warehouse.tenant_id == document.tenant_id,
                        Warehouse.id.in_(
                            {document.warehouse_id, document.target_warehouse_id} - {None}
                        ),
                    )
                )
            )
            .tuples()
            .all()
        )
    return {
        "id": str(document.id),
        "number": document.number,
        "kind": document.kind,
        "status": document.status,
        "version": document.version,
        "warehouse_id": str(document.warehouse_id),
        "warehouse_name": warehouse_names.get(document.warehouse_id),
        "target_warehouse_name": warehouse_names.get(document.target_warehouse_id)
        if document.target_warehouse_id
        else None,
        "target_warehouse_id": str(document.target_warehouse_id)
        if document.target_warehouse_id
        else None,
        "reversal_of_id": str(document.reversal_of_id) if document.reversal_of_id else None,
        "document_at": document.document_at.isoformat(),
        "created_at": document.created_at.isoformat(),
        "actor_id": str(document.actor_id),
        "posted_by": str(document.posted_by) if document.posted_by else None,
        "comment": document.comment,
        "posted_at": document.posted_at.isoformat() if document.posted_at else None,
        "lines": [
            {
                "id": str(line.id),
                "product_id": str(line.product_id),
                "quantity": str(line.quantity),
                "snapshot": line.snapshot,
                "stock_version": line.stock_version,
                "counted_from": str(line.counted_from) if line.counted_from is not None else None,
            }
            for line in lines
        ],
    }


def _version(document: StockDocument, expected: int, state: str) -> None:
    if document.version != expected or document.status != state:
        raise StockError("stock_version_conflict", "Состояние или версия документа изменились.")


async def _fill_lines(
    session: AsyncSession, context: TenantContext, document: StockDocument, data: DocumentCreate
) -> None:
    products = await _endpoints(
        session,
        context.tenant_id,
        {data.warehouse_id} | ({data.target_warehouse_id} if data.target_warehouse_id else set()),
        {line.product_id for line in data.lines},
    )
    balances = await _balances(
        session, context.tenant_id, {(data.warehouse_id, line.product_id) for line in data.lines}
    )
    for index, line in enumerate(data.lines, 1):
        product, unit = products[line.product_id]
        amount = quantity(line.quantity, unit.quantity_scale, allow_zero=data.kind == "adjustment")
        balance = balances[(data.warehouse_id, product.id)]
        session.add(
            StockLine(
                id=uuid4(),
                tenant_id=context.tenant_id,
                document_id=document.id,
                product_id=product.id,
                line_no=index,
                quantity=amount,
                counted_from=balance.on_hand if data.kind == "adjustment" else None,
                stock_version=balance.stock_version if data.kind == "adjustment" else None,
                snapshot={"sku": product.sku, "name": product.name, "unit": unit.label},
            )
        )


@transactional
async def create_document(
    session: AsyncSession, context: TenantContext, data: DocumentCreate
) -> dict[str, Any]:
    return await _create_document(session, context, data)


@transactional
async def create_document_from_crm(
    session: AsyncSession, context: TenantContext, data: DocumentFromCrmCreate
) -> dict[str, Any]:
    from fastapi import HTTPException

    from app.modules.relationships.schemas import EntityReference, RelationshipCreate
    from app.modules.relationships.service import create_relationship
    from app.platform_core.authorization.permissions import has_permission

    if not has_permission(context.role_code, "relationship.manage"):
        raise HTTPException(403, detail="Нет права на создание связей.")
    result = await _create_document(session, context, data)
    await create_relationship(
        session,
        context,
        RelationshipCreate(
            relation_code=f"warehouse.document_{data.source.entity_type}",
            source=EntityReference(
                product_code="warehouse", entity_type="document", entity_id=result["id"]
            ),
            target=EntityReference(
                product_code="crm",
                entity_type=data.source.entity_type,
                entity_id=data.source.entity_id,
            ),
        ),
        commit=False,
    )
    return result


async def _create_document(
    session: AsyncSession, context: TenantContext, data: DocumentCreate
) -> dict[str, Any]:
    identifier = uuid4()
    document = StockDocument(
        id=identifier,
        tenant_id=context.tenant_id,
        number=str(identifier),
        kind=data.kind,
        warehouse_id=data.warehouse_id,
        target_warehouse_id=data.target_warehouse_id,
        actor_id=context.user_id,
        document_at=data.document_at,
        comment=data.comment,
        status="draft",
        version=1,
    )
    # Внешние ключи документа требуют существующих складов; строки добавляются после flush.
    await _endpoints(
        session,
        context.tenant_id,
        {data.warehouse_id} | ({data.target_warehouse_id} if data.target_warehouse_id else set()),
        {line.product_id for line in data.lines},
    )
    session.add(document)
    await session.flush()
    await _fill_lines(session, context, document, data)
    await _record(session, context, "document.created", document.id, {}, document=True)
    await session.flush()
    return await document_result(session, document)


@transactional
async def edit_document(
    session: AsyncSession, context: TenantContext, document_id: UUID, data: DocumentEdit
) -> dict[str, Any]:
    document = await _get(session, StockDocument, context.tenant_id, document_id, lock=True)
    _version(document, data.expected_version, "draft")
    old_lines = list(
        await session.scalars(
            select(StockLine).where(
                StockLine.tenant_id == context.tenant_id, StockLine.document_id == document.id
            )
        )
    )
    # Старые и новые endpoints блокируются до изменения ссылок в одном порядке.
    await _endpoints(
        session,
        context.tenant_id,
        {document.warehouse_id, data.warehouse_id}
        | ({document.target_warehouse_id} if document.target_warehouse_id else set())
        | ({data.target_warehouse_id} if data.target_warehouse_id else set()),
        {line.product_id for line in data.lines} | {line.product_id for line in old_lines},
    )
    await session.execute(
        delete(StockLine).where(
            StockLine.tenant_id == context.tenant_id, StockLine.document_id == document.id
        )
    )
    for field in ("kind", "warehouse_id", "target_warehouse_id", "document_at", "comment"):
        setattr(document, field, getattr(data, field))
    document.version += 1
    await _fill_lines(session, context, document, data)
    await _record(
        session,
        context,
        "document.updated",
        document.id,
        {"version": document.version},
        document=True,
    )
    await session.flush()
    return await document_result(session, document)


@transactional
async def cancel_document(
    session: AsyncSession, context: TenantContext, document_id: UUID, data: ReasonCommand
) -> dict[str, Any]:
    document = await _get(session, StockDocument, context.tenant_id, document_id, lock=True)
    _version(document, data.expected_version, "draft")
    document.status = "cancelled"
    document.version += 1
    await _record(
        session, context, "document.cancelled", document.id, {"reason": data.reason}, document=True
    )
    return await document_result(session, document)


@transactional
async def post_document(
    session: AsyncSession, context: TenantContext, document_id: UUID, data: DocumentPost, key: str
) -> dict[str, Any]:
    command = await _command(
        session,
        context,
        "document.post",
        key,
        {"id": str(document_id), **data.model_dump(mode="json")},
    )
    if command.result is not None:
        return command.result
    document = await _get(session, StockDocument, context.tenant_id, document_id, lock=True)
    _version(document, data.expected_version, "draft")
    lines = list(
        await session.scalars(
            select(StockLine)
            .where(StockLine.tenant_id == context.tenant_id, StockLine.document_id == document.id)
            .order_by(StockLine.line_no)
        )
    )
    if not lines:
        raise StockError("empty_document", "В документе нет строк.")
    warehouses = {document.warehouse_id} | (
        {document.target_warehouse_id} if document.target_warehouse_id else set()
    )
    products = await _endpoints(
        session, context.tenant_id, warehouses, {line.product_id for line in lines}
    )
    balances = await _balances(
        session,
        context.tenant_id,
        {(warehouse, line.product_id) for warehouse in warehouses for line in lines},
    )
    if data.reservations and document.kind != "issue":
        raise StockError("invalid_reservation", "Резервы используются только в расходе.")
    line_by_product = {line.product_id: line for line in lines}
    consumed: dict[UUID, Decimal] = {}
    for use in sorted(data.reservations, key=lambda value: value.reservation_id):
        reservation = await _get(
            session, StockReservation, context.tenant_id, use.reservation_id, lock=True
        )
        if (
            use.product_id not in line_by_product
            or reservation.product_id != use.product_id
            or reservation.warehouse_id != document.warehouse_id
        ):
            raise StockError("invalid_reservation", "Резерв относится к другому складу или товару.")
        amount = quantity(use.quantity, products[use.product_id][1].quantity_scale)
        if amount > reservation.remaining:
            raise StockError("invalid_reservation", "Недостаточно непогашенного резерва.")
        reservation.remaining -= amount
        reservation.consumed += amount
        consumed[use.product_id] = consumed.get(use.product_id, ZERO) + amount
        session.add(
            ReservationEntry(
                tenant_id=context.tenant_id,
                reservation_id=reservation.id,
                document_line_id=line_by_product[use.product_id].id,
                kind="consumed",
                quantity=amount,
                actor_id=context.user_id,
            )
        )
        await _event(session, context, "reservation.consumed", reservation.id)
    for line in lines:
        amount = quantity(
            line.quantity,
            products[line.product_id][1].quantity_scale,
            allow_zero=document.kind == "adjustment",
        )
        product, unit = products[line.product_id]
        line.snapshot = {"sku": product.sku, "name": product.name, "unit": unit.label}
        balance = balances[(document.warehouse_id, line.product_id)]
        delta = amount
        if document.kind == "issue":
            new_hand, new_reserved = after_issue(
                balance.on_hand, balance.reserved, amount, consumed.get(line.product_id, ZERO)
            )
            balance.on_hand, balance.reserved = new_hand, new_reserved
            delta = -amount
        elif document.kind == "transfer":
            balance.on_hand, balance.reserved = after_issue(
                balance.on_hand, balance.reserved, amount
            )
        elif document.kind == "adjustment":
            if line.stock_version != balance.stock_version:
                raise StockError(
                    "inventory_stale", "После пересчёта были движения. Обновите пересчёт."
                )
            assert line.counted_from is not None
            delta = amount - line.counted_from
            checked_balance(balance.on_hand + delta, balance.reserved)
            balance.on_hand += delta
        else:
            checked_balance(balance.on_hand + amount, balance.reserved)
            balance.on_hand += amount
        if document.kind == "transfer":
            assert document.target_warehouse_id is not None
            target = balances[(document.target_warehouse_id, line.product_id)]
            checked_balance(target.on_hand + amount, target.reserved)
            target.on_hand += amount
            target.stock_version += 1
            session.add(
                StockMovement(
                    tenant_id=context.tenant_id,
                    document_line_id=line.id,
                    product_id=line.product_id,
                    warehouse_id=target.warehouse_id,
                    signed_quantity=amount,
                    leg=1,
                )
            )
            delta = -amount
        if delta:
            balance.stock_version += 1
            session.add(
                StockMovement(
                    tenant_id=context.tenant_id,
                    document_line_id=line.id,
                    product_id=line.product_id,
                    warehouse_id=balance.warehouse_id,
                    signed_quantity=delta,
                    leg=0,
                )
            )
    # Сначала строки и движения, затем неизменяемое состояние документа.
    await session.flush()
    document.status = "posted"
    document.version += 1
    document.posted_at, document.posted_by = datetime.now(UTC), context.user_id
    await _record(session, context, "document.posted", document.id, {}, document=True)
    await publish_document_change(session, context, document, "posted")
    command.result = await document_result(session, document)
    return command.result


@transactional
async def reverse_document(
    session: AsyncSession, context: TenantContext, document_id: UUID, data: ReasonCommand, key: str
) -> dict[str, Any]:
    command = await _command(
        session,
        context,
        "document.reverse",
        key,
        {"id": str(document_id), **data.model_dump(mode="json")},
    )
    if command.result is not None:
        return command.result
    original = await _get(session, StockDocument, context.tenant_id, document_id, lock=True)
    _version(original, data.expected_version, "posted")
    if original.kind == "reversal":
        raise StockError("invalid_reversal", "Сторно нельзя сторнировать повторно.")
    lines = list(
        await session.scalars(
            select(StockLine)
            .where(StockLine.tenant_id == context.tenant_id, StockLine.document_id == original.id)
            .order_by(StockLine.line_no)
        )
    )
    moves = list(
        await session.scalars(
            select(StockMovement).where(
                StockMovement.tenant_id == context.tenant_id,
                StockMovement.document_line_id.in_([line.id for line in lines]),
            )
        )
    )
    await _endpoints(
        session,
        context.tenant_id,
        {move.warehouse_id for move in moves},
        {line.product_id for line in lines},
        allow_archived=True,
    )
    balances = await _balances(
        session, context.tenant_id, {(move.warehouse_id, move.product_id) for move in moves}
    )
    reversal_id = uuid4()
    reversal = StockDocument(
        id=reversal_id,
        tenant_id=context.tenant_id,
        number=str(reversal_id),
        kind="reversal",
        status="draft",
        warehouse_id=original.warehouse_id,
        reversal_of_id=original.id,
        actor_id=context.user_id,
        document_at=datetime.now(UTC),
        comment=data.reason,
        version=1,
    )
    session.add(reversal)
    await session.flush()
    line_ids = {}
    for line in lines:
        identifier = uuid4()
        line_ids[line.id] = identifier
        session.add(
            StockLine(
                id=identifier,
                tenant_id=context.tenant_id,
                document_id=reversal.id,
                product_id=line.product_id,
                line_no=line.line_no,
                quantity=line.quantity,
                snapshot=line.snapshot,
            )
        )
    await session.flush()
    for move in moves:
        balance = balances[(move.warehouse_id, move.product_id)]
        checked_balance(balance.on_hand - move.signed_quantity, balance.reserved)
        balance.on_hand -= move.signed_quantity
        balance.stock_version += 1
        session.add(
            StockMovement(
                tenant_id=context.tenant_id,
                document_line_id=line_ids[move.document_line_id],
                product_id=move.product_id,
                warehouse_id=move.warehouse_id,
                leg=move.leg,
                signed_quantity=-move.signed_quantity,
                reverses_movement_id=move.id,
            )
        )
    await session.flush()
    reversal.status, reversal.posted_at, reversal.posted_by = (
        "posted",
        datetime.now(UTC),
        context.user_id,
    )
    original.status = "reversed"
    original.version += 1
    await _record(
        session,
        context,
        "document.reversed",
        original.id,
        {"reversal_id": str(reversal.id), "reason": data.reason},
        document=True,
    )
    await _record(
        session,
        context,
        "document.posted",
        reversal.id,
        {"original_id": str(original.id)},
        document=True,
    )
    await publish_document_change(session, context, original, "reversed", reversal.id)
    command.result = await document_result(session, reversal)
    return command.result


def reservation_result(item: StockReservation) -> dict[str, Any]:
    return {
        "id": str(item.id),
        "warehouse_id": str(item.warehouse_id),
        "product_id": str(item.product_id),
        "initial": str(item.initial),
        "remaining": str(item.remaining),
        "consumed": str(item.consumed),
        "released": str(item.released),
        "status": "active" if item.remaining else "closed",
        "comment": item.comment,
    }


@transactional
async def create_reservation(
    session: AsyncSession, context: TenantContext, data: ReserveCreate, key: str
) -> dict[str, Any]:
    command = await _command(
        session, context, "reservation.create", key, data.model_dump(mode="json")
    )
    if command.result is not None:
        return command.result
    products = await _endpoints(session, context.tenant_id, {data.warehouse_id}, {data.product_id})
    amount = quantity(data.quantity, products[data.product_id][1].quantity_scale)
    balance = (await _balances(session, context.tenant_id, {(data.warehouse_id, data.product_id)}))[
        (data.warehouse_id, data.product_id)
    ]
    checked_balance(balance.on_hand, balance.reserved + amount)
    balance.reserved += amount
    item = StockReservation(
        id=uuid4(),
        tenant_id=context.tenant_id,
        warehouse_id=data.warehouse_id,
        product_id=data.product_id,
        initial=amount,
        remaining=amount,
        consumed=ZERO,
        released=ZERO,
        actor_id=context.user_id,
        comment=data.comment,
    )
    session.add(item)
    await session.flush()
    session.add(
        ReservationEntry(
            tenant_id=context.tenant_id,
            reservation_id=item.id,
            kind="created",
            quantity=amount,
            actor_id=context.user_id,
        )
    )
    await _record(session, context, "reservation.created", item.id, {"quantity": str(amount)})
    await _event(session, context, "reservation.created", item.id)
    command.result = reservation_result(item)
    return command.result


@transactional
async def release_reservation(
    session: AsyncSession,
    context: TenantContext,
    reservation_id: UUID,
    data: QuantityCommand,
    key: str,
) -> dict[str, Any]:
    command = await _command(
        session,
        context,
        "reservation.release",
        key,
        {"id": str(reservation_id), **data.model_dump(mode="json")},
    )
    if command.result is not None:
        return command.result
    initial = await _get(session, StockReservation, context.tenant_id, reservation_id)
    products = await _endpoints(
        session,
        context.tenant_id,
        {initial.warehouse_id},
        {initial.product_id},
        allow_archived=True,
    )
    balance = (
        await _balances(session, context.tenant_id, {(initial.warehouse_id, initial.product_id)})
    )[(initial.warehouse_id, initial.product_id)]
    item = await _get(session, StockReservation, context.tenant_id, reservation_id, lock=True)
    amount = quantity(data.quantity, products[item.product_id][1].quantity_scale)
    if amount > item.remaining:
        raise StockError(
            "invalid_reservation", "Освобождаемое количество превышает остаток резерва."
        )
    item.remaining -= amount
    item.released += amount
    checked_balance(balance.on_hand, balance.reserved - amount)
    balance.reserved -= amount
    session.add(
        ReservationEntry(
            tenant_id=context.tenant_id,
            reservation_id=item.id,
            kind="released",
            quantity=amount,
            actor_id=context.user_id,
        )
    )
    await _record(session, context, "reservation.released", item.id, {"quantity": str(amount)})
    await _event(session, context, "reservation.released", item.id)
    command.result = reservation_result(item)
    return command.result


async def get_document(session: AsyncSession, tenant_id: UUID, document_id: UUID) -> dict[str, Any]:
    return await document_result(
        session, await _get(session, StockDocument, tenant_id, document_id)
    )


async def list_documents(
    session: AsyncSession,
    tenant_id: UUID,
    limit: int,
    offset: int,
    *,
    search: str | None = None,
    kind: str | None = None,
    status: str | None = None,
    sort_by: str = "default",
    order: str = "desc",
) -> dict[str, Any]:
    conditions = [StockDocument.tenant_id == tenant_id]
    if search and search.strip():
        conditions.append(
            or_(
                StockDocument.number.icontains(search.strip(), autoescape=True),
                StockDocument.comment.icontains(search.strip(), autoescape=True),
            )
        )
    if kind is not None:
        conditions.append(StockDocument.kind == kind)
    if status is not None:
        conditions.append(StockDocument.status == status)
    sort_columns = {
        "default": StockDocument.created_at,
        "name": StockDocument.number,
        "status": StockDocument.status,
        "date": StockDocument.document_at,
        "comment": StockDocument.comment,
        "warehouse": select(Warehouse.name)
        .where(
            Warehouse.id == StockDocument.warehouse_id,
            Warehouse.tenant_id == StockDocument.tenant_id,
        )
        .scalar_subquery(),
        "lines": select(func.count(StockLine.id))
        .where(
            StockLine.document_id == StockDocument.id,
            StockLine.tenant_id == StockDocument.tenant_id,
        )
        .scalar_subquery(),
    }
    sort_column = sort_columns.get(sort_by, StockDocument.created_at)
    documents = list(
        await session.scalars(
            select(StockDocument)
            .where(*conditions)
            .order_by(
                sort_column.desc() if order == "desc" else sort_column.asc(), StockDocument.id
            )
            .limit(limit)
            .offset(offset)
        )
    )
    # Строки и названия загружаются на страницу, а не отдельными запросами на каждый документ.
    grouped_lines: dict[UUID, list[StockLine]] = {}
    warehouse_names: dict[UUID, str] = {}
    if documents:
        lines = await session.scalars(
            select(StockLine)
            .where(
                StockLine.tenant_id == tenant_id,
                StockLine.document_id.in_([item.id for item in documents]),
            )
            .order_by(StockLine.document_id, StockLine.line_no)
        )
        for line in lines:
            grouped_lines.setdefault(line.document_id, []).append(line)
        warehouse_ids = {item.warehouse_id for item in documents}
        warehouse_ids.update(
            item.target_warehouse_id for item in documents if item.target_warehouse_id is not None
        )
        warehouse_names = dict(
            (
                await session.execute(
                    select(Warehouse.id, Warehouse.name).where(
                        Warehouse.tenant_id == tenant_id,
                        Warehouse.id.in_(warehouse_ids),
                    )
                )
            )
            .tuples()
            .all()
        )
    return {
        "items": [
            await document_result(
                session,
                row,
                lines=grouped_lines.get(row.id, []),
                warehouse_names=warehouse_names,
            )
            for row in documents
        ],
        "total": await session.scalar(
            select(func.count()).select_from(StockDocument).where(*conditions)
        ),
        "limit": limit,
        "offset": offset,
    }


async def stock_balances(
    session: AsyncSession,
    tenant_id: UUID,
    warehouse_id: UUID | None,
    product_id: UUID | None,
    limit: int,
    offset: int,
    search: str | None = None,
    sort_by: str = "default",
    order: str = "asc",
) -> dict[str, Any]:
    conditions = [StockBalance.tenant_id == tenant_id]
    if warehouse_id is not None:
        conditions.append(StockBalance.warehouse_id == warehouse_id)
    if product_id is not None:
        conditions.append(StockBalance.product_id == product_id)
    if search and search.strip():
        conditions.append(
            or_(
                Warehouse.name.icontains(search.strip(), autoescape=True),
                Warehouse.code.icontains(search.strip(), autoescape=True),
                WarehouseProduct.name.icontains(search.strip(), autoescape=True),
                WarehouseProduct.sku.icontains(search.strip(), autoescape=True),
            )
        )
    selection = (
        select(
            StockBalance,
            Warehouse.name,
            WarehouseProduct.name,
            WarehouseProduct.sku,
            WarehouseProduct.unit,
        )
        .join(
            Warehouse,
            (Warehouse.id == StockBalance.warehouse_id)
            & (Warehouse.tenant_id == StockBalance.tenant_id),
        )
        .join(
            WarehouseProduct,
            (WarehouseProduct.id == StockBalance.product_id)
            & (WarehouseProduct.tenant_id == StockBalance.tenant_id),
        )
        .where(*conditions)
    )
    sort_columns = {
        "default": StockBalance.warehouse_id,
        "product": WarehouseProduct.name,
        "warehouse_name": Warehouse.name,
        "unit": WarehouseProduct.unit,
        "on_hand": StockBalance.on_hand,
        "reserved": StockBalance.reserved,
        "available": StockBalance.on_hand - StockBalance.reserved,
    }
    sort_column = sort_columns.get(sort_by, StockBalance.warehouse_id)
    rows = await session.execute(
        selection.order_by(
            sort_column.desc() if order == "desc" else sort_column.asc(),
            StockBalance.warehouse_id,
            StockBalance.product_id,
        )
        .limit(limit)
        .offset(offset)
    )
    return {
        "items": [
            {
                "warehouse_id": str(row.warehouse_id),
                "product_id": str(row.product_id),
                "warehouse_name": warehouse_name,
                "product_name": product_name,
                "product_sku": sku,
                "unit": unit,
                "on_hand": str(row.on_hand),
                "reserved": str(row.reserved),
                "available": str(row.on_hand - row.reserved),
                "stock_version": row.stock_version,
            }
            for row, warehouse_name, product_name, sku, unit in rows
        ],
        "total": await session.scalar(select(func.count()).select_from(selection.subquery())),
        "limit": limit,
        "offset": offset,
    }


async def stock_movements(
    session: AsyncSession,
    tenant_id: UUID,
    warehouse_id: UUID | None,
    product_id: UUID | None,
    limit: int,
    offset: int,
    sort_by: str = "date",
    order: str = "asc",
) -> list[dict[str, Any]]:
    conditions = [StockMovement.tenant_id == tenant_id]
    if warehouse_id is not None:
        conditions.append(StockMovement.warehouse_id == warehouse_id)
    if product_id is not None:
        conditions.append(StockMovement.product_id == product_id)
    sort_columns = {
        "default": StockMovement.created_at,
        "date": StockMovement.created_at,
        "quantity": StockMovement.signed_quantity,
        "unit": WarehouseProduct.unit,
    }
    sort_column = sort_columns.get(sort_by, StockMovement.created_at)
    rows = await session.execute(
        select(
            StockMovement,
            Warehouse.name,
            WarehouseProduct.name,
            WarehouseProduct.sku,
            WarehouseProduct.unit,
        )
        .join(
            Warehouse,
            (Warehouse.id == StockMovement.warehouse_id)
            & (Warehouse.tenant_id == StockMovement.tenant_id),
        )
        .join(
            WarehouseProduct,
            (WarehouseProduct.id == StockMovement.product_id)
            & (WarehouseProduct.tenant_id == StockMovement.tenant_id),
        )
        .where(*conditions)
        .order_by(sort_column.desc() if order == "desc" else sort_column.asc(), StockMovement.id)
        .limit(limit)
        .offset(offset)
    )
    return [
        {
            "id": str(row.id),
            "document_line_id": str(row.document_line_id),
            "warehouse_id": str(row.warehouse_id),
            "product_id": str(row.product_id),
            "warehouse_name": warehouse_name,
            "product_name": product_name,
            "product_sku": sku,
            "unit": unit,
            "quantity": str(row.signed_quantity),
            "created_at": row.created_at.isoformat(),
            "reverses_movement_id": str(row.reverses_movement_id)
            if row.reverses_movement_id
            else None,
        }
        for row, warehouse_name, product_name, sku, unit in rows
    ]


async def ensure_unit(
    session: AsyncSession, tenant_id: UUID, label: str, scale: int | None = None
) -> StockUnit:
    await session.execute(
        insert(StockUnit)
        .values(
            id=uuid4(),
            tenant_id=tenant_id,
            label=label,
            quantity_scale=(0 if label == "шт." else 6) if scale is None else scale,
        )
        .on_conflict_do_nothing()
    )
    unit = await session.scalar(
        select(StockUnit).where(StockUnit.tenant_id == tenant_id, StockUnit.label == label)
    )
    assert unit is not None
    if scale is not None and unit.quantity_scale != scale:
        raise StockError("unit_conflict", "Единица уже существует с другой точностью.")
    return unit


@transactional
async def create_unit(
    session: AsyncSession, context: TenantContext, data: UnitCreate
) -> dict[str, Any]:
    unit = await ensure_unit(session, context.tenant_id, data.label, data.quantity_scale)
    await _record(
        session,
        context,
        "unit.created",
        unit.id,
        {"label": unit.label, "quantity_scale": unit.quantity_scale},
    )
    return {"id": str(unit.id), "label": unit.label, "quantity_scale": unit.quantity_scale}


@transactional
async def update_unit(
    session: AsyncSession, context: TenantContext, unit_id: UUID, data: UnitCreate
) -> dict[str, Any]:
    unit = await _get(session, StockUnit, context.tenant_id, unit_id, lock=True)
    products = list(
        await session.scalars(
            select(WarehouseProduct)
            .where(
                WarehouseProduct.tenant_id == context.tenant_id, WarehouseProduct.unit_id == unit_id
            )
            .order_by(WarehouseProduct.id)
            .with_for_update()
        )
    )
    for product in products:
        await guard_catalogue(session, context.tenant_id, "product", product.id, changing_unit=True)
    if data.label != unit.label:
        raise StockError(
            "unit_label_immutable", "Обозначение единицы неизменно. Создайте другую единицу."
        )
    unit.quantity_scale = data.quantity_scale
    await _record(
        session, context, "unit.updated", unit.id, {"quantity_scale": data.quantity_scale}
    )
    return {"id": str(unit.id), "label": unit.label, "quantity_scale": unit.quantity_scale}


async def lock_catalogue(
    session: AsyncSession,
    tenant_id: UUID,
    entity_type: str,
    entity_id: UUID,
    *,
    extra_units: set[UUID] | None = None,
) -> None:
    await _endpoints(
        session,
        tenant_id,
        {entity_id} if entity_type == "warehouse" else set(),
        {entity_id} if entity_type != "warehouse" else set(),
        allow_archived=True,
        extra_units=extra_units,
    )


async def guard_catalogue(
    session: AsyncSession,
    tenant_id: UUID,
    entity_type: str,
    entity_id: UUID,
    *,
    deleting: bool = False,
    changing_unit: bool = False,
) -> None:
    balance_column = (
        StockBalance.warehouse_id if entity_type == "warehouse" else StockBalance.product_id
    )
    if changing_unit:
        used = await session.scalar(
            select(StockMovement.id)
            .where(StockMovement.tenant_id == tenant_id, StockMovement.product_id == entity_id)
            .limit(1)
        )
        reserved = await session.scalar(
            select(StockReservation.id)
            .where(
                StockReservation.tenant_id == tenant_id, StockReservation.product_id == entity_id
            )
            .limit(1)
        )
        if used or reserved:
            raise StockError(
                "unit_locked", "Единица товара с историей движений или резервов неизменяема."
            )
        return
    balance = await session.scalar(
        select(StockBalance.id)
        .where(
            StockBalance.tenant_id == tenant_id,
            balance_column == entity_id,
            (StockBalance.on_hand != 0) | (StockBalance.reserved != 0),
        )
        .limit(1)
    )
    if balance:
        raise StockError("stock_in_use", "Сначала обнулите остатки и освободите резервы.")
    if deleting:
        if entity_type == "warehouse":
            reference = await session.scalar(
                select(StockDocument.id)
                .where(
                    StockDocument.tenant_id == tenant_id,
                    (StockDocument.warehouse_id == entity_id)
                    | (StockDocument.target_warehouse_id == entity_id),
                )
                .limit(1)
            )
        else:
            reference = await session.scalar(
                select(StockLine.id)
                .where(StockLine.tenant_id == tenant_id, StockLine.product_id == entity_id)
                .limit(1)
            )
        reservation_column = (
            StockReservation.warehouse_id
            if entity_type == "warehouse"
            else StockReservation.product_id
        )
        reserved = await session.scalar(
            select(StockReservation.id)
            .where(StockReservation.tenant_id == tenant_id, reservation_column == entity_id)
            .limit(1)
        )
        if reference or reserved:
            raise StockError(
                "stock_history_exists",
                "Объект используется в складской истории. Доступно архивирование.",
            )
        await session.execute(
            delete(StockBalance).where(
                StockBalance.tenant_id == tenant_id, balance_column == entity_id
            )
        )
