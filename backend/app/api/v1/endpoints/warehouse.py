from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import (
    get_tenant_db_session as get_db_session,
    require_core_permission as require_permission,
    require_core_product as require_product,
)
from app.core.schemas import ListQuery, ListResponse
from app.core.tenant import TenantContext
from app.modules.warehouse import service
from app.modules.warehouse.models import Warehouse, WarehouseProduct
from app.modules.warehouse.schemas import (
    WarehouseCreate,
    WarehouseProductCreate,
    WarehouseProductResponse,
    WarehouseProductUpdate,
    WarehouseResponse,
    WarehouseUpdate,
)
from app.platform_core.authorization.permissions import (
    PERMISSION_WAREHOUSE_DELETE,
    PERMISSION_WAREHOUSE_MANAGE,
    PERMISSION_WAREHOUSE_VIEW,
)

router = APIRouter(
    prefix="/warehouse", tags=["Warehouse"], dependencies=[Depends(require_product("warehouse"))]
)


@router.get("/warehouses", response_model=ListResponse[WarehouseResponse], summary="Список складов")
async def list_warehouses(
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_WAREHOUSE_VIEW))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    page: Annotated[ListQuery, Depends()],
    search: Annotated[str | None, Query(max_length=200)] = None,
    include_archived: bool = False,
) -> ListResponse[WarehouseResponse]:
    items, total = await service.list_warehouses(
        session, context.tenant_id, page, search, include_archived
    )
    return ListResponse(items=items, total=total, limit=page.limit, offset=page.offset)


@router.post(
    "/warehouses",
    response_model=WarehouseResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Создание склада",
)
async def create_warehouse(
    data: WarehouseCreate,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_WAREHOUSE_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> Warehouse:
    return await service.create_warehouse(session, context, data)


@router.get("/warehouses/{entity_id}", response_model=WarehouseResponse, summary="Карточка склада")
async def get_warehouse(
    entity_id: UUID,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_WAREHOUSE_VIEW))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> Warehouse:
    return await service.get_warehouse(session, context.tenant_id, entity_id)


@router.patch(
    "/warehouses/{entity_id}", response_model=WarehouseResponse, summary="Изменение склада"
)
async def update_warehouse(
    entity_id: UUID,
    data: WarehouseUpdate,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_WAREHOUSE_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> Warehouse:
    return await service.update_warehouse(session, context, entity_id, data)


@router.get(
    "/products", response_model=ListResponse[WarehouseProductResponse], summary="Каталог товаров"
)
async def list_products(
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_WAREHOUSE_VIEW))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    page: Annotated[ListQuery, Depends()],
    search: Annotated[str | None, Query(max_length=200)] = None,
    include_archived: bool = False,
) -> ListResponse[WarehouseProductResponse]:
    items, total = await service.list_products(
        session, context.tenant_id, page, search, include_archived
    )
    return ListResponse(items=items, total=total, limit=page.limit, offset=page.offset)


@router.post(
    "/products",
    response_model=WarehouseProductResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Создание товара",
)
async def create_product(
    data: WarehouseProductCreate,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_WAREHOUSE_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> WarehouseProduct:
    return await service.create_product(session, context, data)


@router.get(
    "/products/{entity_id}", response_model=WarehouseProductResponse, summary="Карточка товара"
)
async def get_product(
    entity_id: UUID,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_WAREHOUSE_VIEW))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> WarehouseProduct:
    return await service.get_product(session, context.tenant_id, entity_id)


@router.patch(
    "/products/{entity_id}", response_model=WarehouseProductResponse, summary="Изменение товара"
)
async def update_product(
    entity_id: UUID,
    data: WarehouseProductUpdate,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_WAREHOUSE_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> WarehouseProduct:
    return await service.update_product(session, context, entity_id, data)


@router.post(
    "/{entity_type}/{entity_id}/archive",
    response_model=WarehouseResponse | WarehouseProductResponse,
    summary="Архивирование складского объекта",
)
async def archive_entity(
    entity_type: str,
    entity_id: UUID,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_WAREHOUSE_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> Warehouse | WarehouseProduct:
    if entity_type not in {"warehouses", "products"}:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="Неизвестный тип складского объекта.")
    return await service.archive_entity(
        session, context, "warehouse" if entity_type == "warehouses" else "product", entity_id
    )


@router.post(
    "/{entity_type}/{entity_id}/restore",
    response_model=WarehouseResponse | WarehouseProductResponse,
    summary="Восстановление складского объекта",
)
async def restore_entity(
    entity_type: str,
    entity_id: UUID,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_WAREHOUSE_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> Warehouse | WarehouseProduct:
    if entity_type not in {"warehouses", "products"}:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="Неизвестный тип складского объекта.")
    return await service.restore_entity(
        session, context, "warehouse" if entity_type == "warehouses" else "product", entity_id
    )


@router.delete(
    "/{entity_type}/{entity_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Удаление складского объекта",
)
async def delete_entity(
    entity_type: str,
    entity_id: UUID,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_WAREHOUSE_DELETE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> None:
    if entity_type not in {"warehouses", "products"}:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="Неизвестный тип складского объекта.")
    await service.delete_entity(
        session, context, "warehouse" if entity_type == "warehouses" else "product", entity_id
    )
