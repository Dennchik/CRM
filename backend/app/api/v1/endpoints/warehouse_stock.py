"""Транспортный слой документов и количественного учёта WMS."""

from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import get_tenant_db_session, require_core_permission, require_core_product
from app.core.tenant import TenantContext
from app.modules.warehouse import stock_service as service
from app.modules.warehouse.stock_models import (
    StockDocument,
    StockHistory,
    StockReservation,
    StockUnit,
)
from app.modules.warehouse.stock_schemas import (
    BalancePage,
    DocumentCreate,
    DocumentEdit,
    DocumentFromCrmCreate,
    DocumentHistoryResponse,
    DocumentPage,
    DocumentPost,
    DocumentResponse,
    MovementResponse,
    QuantityCommand,
    ReasonCommand,
    ReservationResponse,
    ReserveCreate,
    UnitCreate,
    UnitResponse,
)

router = APIRouter(
    prefix="/warehouse",
    tags=["Warehouse Stock"],
    dependencies=[Depends(require_core_product("warehouse"))],
)
Session = Annotated[AsyncSession, Depends(get_tenant_db_session)]
Viewer = Annotated[TenantContext, Depends(require_core_permission("warehouse.view"))]
Editor = Annotated[TenantContext, Depends(require_core_permission("warehouse.document.manage"))]
Poster = Annotated[TenantContext, Depends(require_core_permission("warehouse.document.post"))]
Reverser = Annotated[TenantContext, Depends(require_core_permission("warehouse.document.reverse"))]
Reserver = Annotated[
    TenantContext, Depends(require_core_permission("warehouse.reservation.manage"))
]
Manager = Annotated[TenantContext, Depends(require_core_permission("warehouse.manage"))]
Key = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)]
Limit = Annotated[int, Query(ge=1, le=200)]
Offset = Annotated[int, Query(ge=0)]


@router.post(
    "/documents",
    response_model=DocumentResponse,
    status_code=201,
    summary="Создать черновик складского документа",
)
async def create_document(
    data: DocumentCreate, context: Editor, session: Session
) -> dict[str, Any]:
    return await service.create_document(session, context, data)


@router.post(
    "/documents/from-crm",
    response_model=DocumentResponse,
    status_code=201,
    summary="Создать складской черновик со связью с компанией или сделкой",
)
async def create_document_from_crm(
    data: DocumentFromCrmCreate, context: Editor, session: Session
) -> dict[str, Any]:
    return await service.create_document_from_crm(session, context, data)


@router.get("/documents", response_model=DocumentPage, summary="Складские документы")
async def list_documents(
    context: Viewer,
    session: Session,
    limit: Limit = 50,
    offset: Offset = 0,
    search: Annotated[str | None, Query(max_length=200)] = None,
    kind: Literal["receipt", "issue", "transfer", "adjustment", "reversal"] | None = None,
    status: Literal["draft", "posted", "cancelled", "reversed"] | None = None,
    sort_by: Literal[
        "default", "name", "status", "date", "warehouse", "lines", "comment"
    ] = "default",
    order: Literal["asc", "desc"] = "desc",
) -> dict[str, Any]:
    return await service.list_documents(
        session,
        context.tenant_id,
        limit,
        offset,
        search=search,
        kind=kind,
        status=status,
        sort_by=sort_by,
        order=order,
    )


@router.get(
    "/documents/{document_id}",
    response_model=DocumentResponse,
    summary="Карточка складского документа",
)
async def get_document(document_id: UUID, context: Viewer, session: Session) -> dict[str, Any]:
    return await service.get_document(session, context.tenant_id, document_id)


@router.put(
    "/documents/{document_id}",
    response_model=DocumentResponse,
    summary="Изменить черновик с проверкой версии",
)
async def edit_document(
    document_id: UUID, data: DocumentEdit, context: Editor, session: Session
) -> dict[str, Any]:
    return await service.edit_document(session, context, document_id, data)


@router.post(
    "/documents/{document_id}/cancel", response_model=DocumentResponse, summary="Отменить черновик"
)
async def cancel_document(
    document_id: UUID, data: ReasonCommand, context: Editor, session: Session
) -> dict[str, Any]:
    return await service.cancel_document(session, context, document_id, data)


@router.post(
    "/documents/{document_id}/post", response_model=DocumentResponse, summary="Провести документ"
)
async def post_document(
    document_id: UUID, data: DocumentPost, context: Poster, session: Session, idempotency_key: Key
) -> dict[str, Any]:
    return await service.post_document(session, context, document_id, data, idempotency_key)


@router.post(
    "/documents/{document_id}/reverse",
    response_model=DocumentResponse,
    summary="Сторнировать проведённый документ",
)
async def reverse_document(
    document_id: UUID,
    data: ReasonCommand,
    context: Reverser,
    session: Session,
    idempotency_key: Key,
) -> dict[str, Any]:
    return await service.reverse_document(session, context, document_id, data, idempotency_key)


@router.get("/balances", response_model=BalancePage, summary="Остатки и доступное количество")
async def balances(
    context: Viewer,
    session: Session,
    warehouse_id: UUID | None = None,
    product_id: UUID | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
    search: Annotated[str | None, Query(max_length=200)] = None,
    sort_by: Literal[
        "default", "product", "warehouse_name", "unit", "on_hand", "reserved", "available"
    ] = "default",
    order: Literal["asc", "desc"] = "asc",
) -> dict[str, Any]:
    return await service.stock_balances(
        session, context.tenant_id, warehouse_id, product_id, limit, offset, search, sort_by, order
    )


@router.post(
    "/reservations",
    response_model=ReservationResponse,
    status_code=201,
    summary="Зарезервировать доступный товар",
)
async def create_reservation(
    data: ReserveCreate, context: Reserver, session: Session, idempotency_key: Key
) -> dict[str, Any]:
    return await service.create_reservation(session, context, data, idempotency_key)


@router.post(
    "/reservations/{reservation_id}/release",
    response_model=ReservationResponse,
    summary="Освободить часть резерва",
)
async def release_reservation(
    reservation_id: UUID,
    data: QuantityCommand,
    context: Reserver,
    session: Session,
    idempotency_key: Key,
) -> dict[str, Any]:
    return await service.release_reservation(
        session, context, reservation_id, data, idempotency_key
    )


@router.get("/reservations", response_model=list[ReservationResponse], summary="Резервы")
async def reservations(
    context: Viewer, session: Session, limit: Limit = 50, offset: Offset = 0
) -> list[dict[str, Any]]:
    rows = await session.scalars(
        select(StockReservation)
        .where(StockReservation.tenant_id == context.tenant_id)
        .order_by(StockReservation.created_at.desc(), StockReservation.id)
        .limit(limit)
        .offset(offset)
    )
    return [service.reservation_result(row) for row in rows]


@router.get(
    "/movements", response_model=list[MovementResponse], summary="Неизменяемый журнал движений"
)
async def movements(
    context: Viewer,
    session: Session,
    warehouse_id: UUID | None = None,
    product_id: UUID | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
    sort_by: Literal["default", "date", "quantity", "unit"] = "date",
    order: Literal["asc", "desc"] = "asc",
) -> list[dict[str, Any]]:
    return await service.stock_movements(
        session, context.tenant_id, warehouse_id, product_id, limit, offset, sort_by, order
    )


@router.get(
    "/documents/{document_id}/history",
    response_model=list[DocumentHistoryResponse],
    summary="История состояний документа",
)
async def document_history(
    document_id: UUID, context: Viewer, session: Session, limit: Limit = 50, offset: Offset = 0
) -> list[dict[str, Any]]:
    await service._get(session, StockDocument, context.tenant_id, document_id)
    rows = await session.scalars(
        select(StockHistory)
        .where(StockHistory.tenant_id == context.tenant_id, StockHistory.document_id == document_id)
        .order_by(StockHistory.created_at, StockHistory.id)
        .limit(limit)
        .offset(offset)
    )
    return [
        {
            "action": row.action,
            "actor_id": str(row.actor_id),
            "created_at": row.created_at.isoformat(),
            "details": row.details,
        }
        for row in rows
    ]


@router.get("/units", response_model=list[UnitResponse], summary="Базовые единицы товаров")
async def units(context: Viewer, session: Session) -> list[dict[str, Any]]:
    rows = await session.scalars(
        select(StockUnit)
        .where(StockUnit.tenant_id == context.tenant_id)
        .order_by(StockUnit.label)
        .limit(200)
    )
    return [
        {"id": str(row.id), "label": row.label, "quantity_scale": row.quantity_scale}
        for row in rows
    ]


@router.post(
    "/units", response_model=UnitResponse, status_code=201, summary="Добавить единицу измерения"
)
async def create_unit(data: UnitCreate, context: Manager, session: Session) -> dict[str, Any]:
    return await service.create_unit(session, context, data)


@router.put(
    "/units/{unit_id}",
    response_model=UnitResponse,
    summary="Изменить точность неиспользованной единицы",
)
async def update_unit(
    unit_id: UUID, data: UnitCreate, context: Manager, session: Session
) -> dict[str, Any]:
    return await service.update_unit(session, context, unit_id, data)
