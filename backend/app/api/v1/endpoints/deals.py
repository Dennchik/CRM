from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import require_permission
from app.core.database import get_db_session
from app.core.schemas import ListQuery, ListResponse
from app.core.tenant import TenantContext
from app.modules.deals import service as deals_service
from app.modules.deals.schemas import (
    DealCreate,
    DealResponse,
    DealStatus,
    DealTransitionResponse,
    DealUpdate,
)
from app.modules.identity_access.permissions import (
    PERMISSION_DEAL_DELETE,
    PERMISSION_DEAL_MANAGE,
    PERMISSION_DEAL_VIEW,
)

router = APIRouter(prefix="/deals", tags=["Deals"])


def _deal_response(row: deals_service.DealRow) -> DealResponse:
    deal, stage_name, pipeline_id, pipeline_name, company_name, contact_name, lead_title = row
    response = DealResponse.model_validate(deal)
    response.stage_name = stage_name
    response.pipeline_id = pipeline_id
    response.pipeline_name = pipeline_name
    response.company_name = company_name
    response.contact_name = contact_name
    response.lead_title = lead_title
    return response


@router.get(
    "",
    response_model=ListResponse[DealResponse],
    summary="Список сделок текущей организации",
)
async def list_deals(
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_DEAL_VIEW))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    page: Annotated[ListQuery, Depends()],
    search: Annotated[str | None, Query(max_length=200)] = None,
    status_filter: Annotated[DealStatus | None, Query(alias="status")] = None,
    pipeline_id: Annotated[UUID | None, Query()] = None,
) -> ListResponse[DealResponse]:
    rows, total = await deals_service.list_deals(
        session, context.tenant_id, page, search, status_filter, pipeline_id
    )
    return ListResponse(
        items=[_deal_response(row) for row in rows],
        total=total,
        limit=page.limit,
        offset=page.offset,
    )


@router.post(
    "",
    response_model=DealResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Создание сделки",
)
async def create_deal(
    data: DealCreate,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_DEAL_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> DealResponse:
    row = await deals_service.create_deal(session, context, data)
    return _deal_response(row)


@router.get(
    "/{deal_id}",
    response_model=DealResponse,
    summary="Карточка сделки",
)
async def get_deal(
    deal_id: UUID,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_DEAL_VIEW))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> DealResponse:
    return _deal_response(await deals_service.get_deal(session, context.tenant_id, deal_id))


@router.get(
    "/{deal_id}/history",
    response_model=ListResponse[DealTransitionResponse],
    summary="История переходов сделки между этапами",
)
async def list_deal_history(
    deal_id: UUID,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_DEAL_VIEW))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    page: Annotated[ListQuery, Depends()],
) -> ListResponse[DealTransitionResponse]:
    rows, total = await deals_service.list_transitions(session, context.tenant_id, deal_id, page)
    return ListResponse(
        items=[DealTransitionResponse.model_validate(row) for row in rows],
        total=total,
        limit=page.limit,
        offset=page.offset,
    )


@router.patch(
    "/{deal_id}",
    response_model=DealResponse,
    summary="Изменение сделки (смена этапа пересчитывает статус)",
)
async def update_deal(
    deal_id: UUID,
    data: DealUpdate,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_DEAL_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> DealResponse:
    row = await deals_service.update_deal(session, context, deal_id, data)
    return _deal_response(row)


@router.delete(
    "/{deal_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Удаление сделки",
)
async def delete_deal(
    deal_id: UUID,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_DEAL_DELETE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> None:
    await deals_service.delete_deal(session, context, deal_id)
