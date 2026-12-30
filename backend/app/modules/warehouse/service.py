from typing import Any, overload
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.entity_lifecycle import ensure_entity_active, set_entity_archive_state
from app.core.query import apply_list_options
from app.core.schemas import ListQuery
from app.core.tenant import TenantContext
from app.modules.audit import service as audit_service
from app.modules.relationships.lifecycle import prepare_endpoint_deletion
from app.modules.relationships.schemas import EntityReference
from app.modules.warehouse.models import Warehouse, WarehouseProduct
from app.modules.warehouse.schemas import (
    WarehouseCreate,
    WarehouseProductCreate,
    WarehouseProductUpdate,
    WarehouseUpdate,
)
from app.modules.warehouse.stock_service import ensure_unit, guard_catalogue, lock_catalogue


@overload
async def _get(
    session: AsyncSession, model: type[Warehouse], tenant_id: UUID, entity_id: UUID
) -> Warehouse: ...


@overload
async def _get(
    session: AsyncSession, model: type[WarehouseProduct], tenant_id: UUID, entity_id: UUID
) -> WarehouseProduct: ...


async def _get(session: AsyncSession, model: Any, tenant_id: UUID, entity_id: UUID) -> Any:
    item = await session.scalar(
        select(model).where(model.id == entity_id, model.tenant_id == tenant_id)
    )
    if item is None:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "warehouse_entity_not_found",
                "message": "Складской объект не найден.",
            },
        )
    return item


async def _list(
    session: AsyncSession,
    model: Any,
    tenant_id: UUID,
    query: ListQuery,
    search: str | None,
    include_archived: bool,
    search_fields: tuple[str, ...],
) -> tuple[list[Any], int]:
    conditions = [model.tenant_id == tenant_id]
    if not include_archived:
        conditions.append(model.archived_at.is_(None))
    if search:
        conditions.append(
            or_(*(getattr(model, field).ilike(f"%{search}%") for field in search_fields))
        )
    statement = apply_list_options(
        select(model).where(*conditions),
        model,
        query,
        {"name", "created_at", "updated_at", "archived_at"}
        | ({"code", "address"} if model is Warehouse else {"sku", "unit", "barcode"}),
        "name",
    ).order_by(model.id)
    items: list[Any] = list(await session.scalars(statement))
    total = await session.scalar(select(func.count()).select_from(model).where(*conditions))
    return items, total or 0


async def _audit(
    session: AsyncSession,
    context: TenantContext,
    event: str,
    item: Warehouse | WarehouseProduct,
) -> None:
    await audit_service.record(
        session,
        event,
        actor_id=context.user_id,
        tenant_id=context.tenant_id,
        details={"entity_id": str(item.id), "name": item.name},
    )


async def list_warehouses(
    session: AsyncSession,
    tenant_id: UUID,
    query: ListQuery,
    search: str | None,
    include_archived: bool,
) -> tuple[list[Warehouse], int]:
    items, total = await _list(
        session, Warehouse, tenant_id, query, search, include_archived, ("code", "name")
    )
    return items, total


async def get_warehouse(session: AsyncSession, tenant_id: UUID, entity_id: UUID) -> Warehouse:
    return await _get(session, Warehouse, tenant_id, entity_id)


async def create_warehouse(
    session: AsyncSession, context: TenantContext, data: WarehouseCreate
) -> Warehouse:
    item = Warehouse(tenant_id=context.tenant_id, **data.model_dump())
    session.add(item)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(
            status_code=409,
            detail={
                "code": "warehouse_code_conflict",
                "message": "Склад с таким кодом уже существует.",
            },
        ) from None
    await _audit(session, context, "warehouse.created", item)
    await session.commit()
    await session.refresh(item)
    return item


async def update_warehouse(
    session: AsyncSession, context: TenantContext, entity_id: UUID, data: WarehouseUpdate
) -> Warehouse:
    item = await get_warehouse(session, context.tenant_id, entity_id)
    ensure_entity_active(item, "warehouse")
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(item, field, value)
    await _audit(session, context, "warehouse.updated", item)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(
            status_code=409,
            detail={
                "code": "warehouse_code_conflict",
                "message": "Склад с таким кодом уже существует.",
            },
        ) from None
    await session.refresh(item)
    return item


async def list_products(
    session: AsyncSession,
    tenant_id: UUID,
    query: ListQuery,
    search: str | None,
    include_archived: bool,
) -> tuple[list[WarehouseProduct], int]:
    items, total = await _list(
        session,
        WarehouseProduct,
        tenant_id,
        query,
        search,
        include_archived,
        ("sku", "name", "barcode"),
    )
    return items, total


async def get_product(session: AsyncSession, tenant_id: UUID, entity_id: UUID) -> WarehouseProduct:
    return await _get(session, WarehouseProduct, tenant_id, entity_id)


async def create_product(
    session: AsyncSession, context: TenantContext, data: WarehouseProductCreate
) -> WarehouseProduct:
    unit = await ensure_unit(session, context.tenant_id, data.unit)
    item = WarehouseProduct(tenant_id=context.tenant_id, unit_id=unit.id, **data.model_dump())
    session.add(item)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(
            status_code=409,
            detail={
                "code": "warehouse_sku_conflict",
                "message": "Товар с таким артикулом уже существует.",
            },
        ) from None
    await _audit(session, context, "warehouse.product.created", item)
    await session.commit()
    await session.refresh(item)
    return item


async def update_product(
    session: AsyncSession, context: TenantContext, entity_id: UUID, data: WarehouseProductUpdate
) -> WarehouseProduct:
    item = await get_product(session, context.tenant_id, entity_id)
    unit = None
    if "unit" in data.model_fields_set:
        if data.unit is None:
            raise HTTPException(status_code=422, detail="Единица товара обязательна.")
        unit = await ensure_unit(session, context.tenant_id, data.unit)
    await lock_catalogue(
        session, context.tenant_id, "product", entity_id, extra_units={unit.id} if unit else None
    )
    if unit is not None and item.unit_id != unit.id:
        await guard_catalogue(session, context.tenant_id, "product", entity_id, changing_unit=True)
        item.unit_id = unit.id
    ensure_entity_active(item, "warehouse product")
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(item, field, value)
    await _audit(session, context, "warehouse.product.updated", item)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(
            status_code=409,
            detail={
                "code": "warehouse_sku_conflict",
                "message": "Товар с таким артикулом уже существует.",
            },
        ) from None
    await session.refresh(item)
    return item


async def _lifecycle(
    session: AsyncSession,
    context: TenantContext,
    entity_type: str,
    entity_id: UUID,
    archived: bool,
) -> Warehouse | WarehouseProduct:
    model = Warehouse if entity_type == "warehouse" else WarehouseProduct
    await lock_catalogue(session, context.tenant_id, entity_type, entity_id)
    item = await _get(session, model, context.tenant_id, entity_id)
    if archived:
        await guard_catalogue(session, context.tenant_id, entity_type, entity_id)
    await set_entity_archive_state(
        session,
        context,
        item,
        entity_type=entity_type,
        display_name=item.name,
        archived=archived,
    )
    await session.commit()
    await session.refresh(item)
    return item


async def archive_entity(
    session: AsyncSession, context: TenantContext, entity_type: str, entity_id: UUID
) -> Warehouse | WarehouseProduct:
    return await _lifecycle(session, context, entity_type, entity_id, True)


async def restore_entity(
    session: AsyncSession, context: TenantContext, entity_type: str, entity_id: UUID
) -> Warehouse | WarehouseProduct:
    return await _lifecycle(session, context, entity_type, entity_id, False)


async def delete_entity(
    session: AsyncSession, context: TenantContext, entity_type: str, entity_id: UUID
) -> None:
    model = Warehouse if entity_type == "warehouse" else WarehouseProduct
    await lock_catalogue(session, context.tenant_id, entity_type, entity_id)
    item = await _get(session, model, context.tenant_id, entity_id)
    await guard_catalogue(session, context.tenant_id, entity_type, entity_id, deleting=True)
    await prepare_endpoint_deletion(
        session,
        context,
        EntityReference(product_code="warehouse", entity_type=entity_type, entity_id=item.id),
    )
    await _audit(session, context, f"warehouse.{entity_type}.deleted", item)
    await session.delete(item)
    await session.commit()


async def lock_entity_for_lifecycle(
    session: AsyncSession, tenant_id: UUID, entity_type: str, entity_id: UUID
) -> None:
    model = Warehouse if entity_type == "warehouse" else WarehouseProduct
    item = await session.scalar(
        select(model).where(model.id == entity_id, model.tenant_id == tenant_id).with_for_update()
    )
    if item is None:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "warehouse_entity_not_found",
                "message": "Складской объект не найден.",
            },
        )
