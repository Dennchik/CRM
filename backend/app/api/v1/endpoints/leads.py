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
from app.modules.leads import service as leads_service
from app.modules.leads.schemas import LeadCreate, LeadResponse, LeadStatus, LeadUpdate
from app.platform_core.authorization.permissions import (
    PERMISSION_LEAD_DELETE,
    PERMISSION_LEAD_MANAGE,
    PERMISSION_LEAD_VIEW,
)

router = APIRouter(prefix="/leads", tags=["Leads"], dependencies=[Depends(require_product("crm"))])


def _lead_response(row: leads_service.LeadRow) -> LeadResponse:
    lead, company_name, contact_name = row
    response = LeadResponse.model_validate(lead)
    response.company_name = company_name
    response.contact_name = contact_name
    return response


@router.get(
    "",
    response_model=ListResponse[LeadResponse],
    summary="Список лидов текущей организации",
)
async def list_leads(
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_LEAD_VIEW))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    page: Annotated[ListQuery, Depends()],
    search: Annotated[str | None, Query(max_length=200)] = None,
    status_filter: Annotated[LeadStatus | None, Query(alias="status")] = None,
    include_archived: Annotated[bool, Query()] = False,
) -> ListResponse[LeadResponse]:
    rows, total = await leads_service.list_leads(
        session, context.tenant_id, page, search, status_filter, include_archived
    )
    return ListResponse(
        items=[_lead_response(row) for row in rows],
        total=total,
        limit=page.limit,
        offset=page.offset,
    )


@router.post(
    "",
    response_model=LeadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Создание лида",
)
async def create_lead(
    data: LeadCreate,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_LEAD_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> LeadResponse:
    lead = await leads_service.create_lead(session, context, data)
    return _lead_response(await leads_service.get_lead(session, context.tenant_id, lead.id))


@router.get(
    "/{lead_id}",
    response_model=LeadResponse,
    summary="Карточка лида",
)
async def get_lead(
    lead_id: UUID,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_LEAD_VIEW))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> LeadResponse:
    return _lead_response(await leads_service.get_lead(session, context.tenant_id, lead_id))


@router.patch(
    "/{lead_id}",
    response_model=LeadResponse,
    summary="Изменение лида",
)
async def update_lead(
    lead_id: UUID,
    data: LeadUpdate,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_LEAD_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> LeadResponse:
    return _lead_response(await leads_service.update_lead(session, context, lead_id, data))


@router.delete(
    "/{lead_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Удаление лида",
)
async def delete_lead(
    lead_id: UUID,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_LEAD_DELETE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> None:
    await leads_service.delete_lead(session, context, lead_id)


@router.post("/{lead_id}/archive", response_model=LeadResponse, summary="Архивирование лида")
async def archive_lead(
    lead_id: UUID,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_LEAD_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> LeadResponse:
    await leads_service.archive_lead(session, context, lead_id)
    return _lead_response(await leads_service.get_lead(session, context.tenant_id, lead_id))


@router.post("/{lead_id}/restore", response_model=LeadResponse, summary="Восстановление лида")
async def restore_lead(
    lead_id: UUID,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_LEAD_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> LeadResponse:
    await leads_service.restore_lead(session, context, lead_id)
    return _lead_response(await leads_service.get_lead(session, context.tenant_id, lead_id))
