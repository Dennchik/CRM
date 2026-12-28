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
from app.modules.companies import service as companies_service
from app.modules.companies.schemas import CompanyCreate, CompanyResponse, CompanyUpdate
from app.platform_core.authorization.permissions import (
    PERMISSION_COMPANY_DELETE,
    PERMISSION_COMPANY_MANAGE,
    PERMISSION_COMPANY_VIEW,
)

router = APIRouter(
    prefix="/companies", tags=["Companies"], dependencies=[Depends(require_product("crm"))]
)


@router.get(
    "",
    response_model=ListResponse[CompanyResponse],
    summary="Список компаний текущей организации",
)
async def list_companies(
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_COMPANY_VIEW))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    page: Annotated[ListQuery, Depends()],
    search: Annotated[str | None, Query(max_length=200)] = None,
    include_archived: Annotated[bool, Query()] = False,
) -> ListResponse[CompanyResponse]:
    items, total = await companies_service.list_companies(
        session, context.tenant_id, page, search, include_archived
    )
    return ListResponse(
        items=[CompanyResponse.model_validate(item) for item in items],
        total=total,
        limit=page.limit,
        offset=page.offset,
    )


@router.post(
    "",
    response_model=CompanyResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Создание компании",
)
async def create_company(
    data: CompanyCreate,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_COMPANY_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> CompanyResponse:
    company = await companies_service.create_company(session, context, data)
    return CompanyResponse.model_validate(company)


@router.get(
    "/{company_id}",
    response_model=CompanyResponse,
    summary="Карточка компании",
)
async def get_company(
    company_id: UUID,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_COMPANY_VIEW))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> CompanyResponse:
    company = await companies_service.get_company(session, context.tenant_id, company_id)
    return CompanyResponse.model_validate(company)


@router.patch(
    "/{company_id}",
    response_model=CompanyResponse,
    summary="Изменение компании",
)
async def update_company(
    company_id: UUID,
    data: CompanyUpdate,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_COMPANY_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> CompanyResponse:
    company = await companies_service.update_company(session, context, company_id, data)
    return CompanyResponse.model_validate(company)


@router.delete(
    "/{company_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Удаление компании",
)
async def delete_company(
    company_id: UUID,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_COMPANY_DELETE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> None:
    await companies_service.delete_company(session, context, company_id)


@router.post(
    "/{company_id}/archive", response_model=CompanyResponse, summary="Архивирование компании"
)
async def archive_company(
    company_id: UUID,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_COMPANY_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> CompanyResponse:
    return CompanyResponse.model_validate(
        await companies_service.archive_company(session, context, company_id)
    )


@router.post(
    "/{company_id}/restore", response_model=CompanyResponse, summary="Восстановление компании"
)
async def restore_company(
    company_id: UUID,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_COMPANY_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> CompanyResponse:
    return CompanyResponse.model_validate(
        await companies_service.restore_company(session, context, company_id)
    )
