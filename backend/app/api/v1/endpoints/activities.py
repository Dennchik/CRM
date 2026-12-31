from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import (
    get_tenant_db_session as get_db_session,
)
from app.api.v1.deps import (
    require_core_permission as require_permission,
)
from app.api.v1.deps import (
    require_core_product as require_product,
)
from app.core.schemas import ListQuery, ListResponse
from app.core.tenant import TenantContext
from app.modules.activities import service as activities_service
from app.modules.activities.errors import CommentScopeError
from app.modules.activities.schemas import (
    ActivityCreate,
    ActivityKind,
    ActivityResponse,
    CommentCreate,
    CommentResponse,
    CommentTargetType,
)
from app.platform_core.authorization.permissions import (
    PERMISSION_ACTIVITY_DELETE,
    PERMISSION_ACTIVITY_MANAGE,
    PERMISSION_ACTIVITY_VIEW,
    PERMISSION_COMMENT_DELETE,
    PERMISSION_COMMENT_MANAGE,
    PERMISSION_COMMENT_VIEW,
)

activities_router = APIRouter(
    prefix="/activities", tags=["Activities"], dependencies=[Depends(require_product("crm"))]
)
comments_router = APIRouter(
    prefix="/comments", tags=["Comments"], dependencies=[Depends(require_product("crm"))]
)


def _activity_response(row: activities_service.ActivityRow) -> ActivityResponse:
    activity, deal_title, company_name, contact_name, lead_title = row
    response = ActivityResponse.model_validate(activity)
    response.deal_title = deal_title
    response.company_name = company_name
    response.contact_name = contact_name
    response.lead_title = lead_title
    return response


@activities_router.get(
    "",
    response_model=ListResponse[ActivityResponse],
    summary="Лента активностей организации",
)
async def list_activities(
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_ACTIVITY_VIEW))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    page: Annotated[ListQuery, Depends()],
    kind: Annotated[ActivityKind | None, Query()] = None,
    deal_id: Annotated[UUID | None, Query()] = None,
    company_id: Annotated[UUID | None, Query()] = None,
    contact_id: Annotated[UUID | None, Query()] = None,
    lead_id: Annotated[UUID | None, Query()] = None,
) -> ListResponse[ActivityResponse]:
    rows, total = await activities_service.list_activities(
        session, context.tenant_id, page, kind, deal_id, company_id, contact_id, lead_id
    )
    return ListResponse(
        items=[_activity_response(row) for row in rows],
        total=total,
        limit=page.limit,
        offset=page.offset,
    )


@activities_router.post(
    "",
    response_model=ActivityResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Регистрация взаимодействия",
)
async def create_activity(
    data: ActivityCreate,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_ACTIVITY_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> ActivityResponse:
    row = await activities_service.create_activity(session, context, data)
    return _activity_response(row)


@activities_router.delete(
    "/{activity_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Удаление активности",
)
async def delete_activity(
    activity_id: UUID,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_ACTIVITY_DELETE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> None:
    await activities_service.delete_activity(session, context, activity_id)


@comments_router.get(
    "",
    response_model=ListResponse[CommentResponse],
    summary="Комментарии сущности",
)
async def list_comments(
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_COMMENT_VIEW))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    page: Annotated[ListQuery, Depends()],
    deal_id: Annotated[UUID | None, Query()] = None,
    company_id: Annotated[UUID | None, Query()] = None,
    contact_id: Annotated[UUID | None, Query()] = None,
    lead_id: Annotated[UUID | None, Query()] = None,
    target_type: Annotated[CommentTargetType | None, Query()] = None,
    target_name: Annotated[str | None, Query(min_length=1, max_length=500)] = None,
) -> ListResponse[CommentResponse]:
    selected = sum(1 for value in (deal_id, company_id, contact_id, lead_id) if value is not None)
    snapshot_scope = target_type is not None and target_name is not None
    if (selected == 1 and not snapshot_scope) or (selected == 0 and snapshot_scope):
        pass
    else:
        raise CommentScopeError()
    rows, total = await activities_service.list_comments(
        session,
        context.tenant_id,
        page,
        deal_id,
        company_id,
        contact_id,
        lead_id,
        target_type,
        target_name,
    )
    return ListResponse(
        items=[CommentResponse.model_validate(row) for row in rows],
        total=total,
        limit=page.limit,
        offset=page.offset,
    )


@comments_router.post(
    "",
    response_model=CommentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Добавление комментария",
)
async def create_comment(
    data: CommentCreate,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_COMMENT_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> CommentResponse:
    comment = await activities_service.create_comment(session, context, data)
    return CommentResponse.model_validate(comment)


@comments_router.delete(
    "/{comment_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Удаление комментария",
)
async def delete_comment(
    comment_id: UUID,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_COMMENT_DELETE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> None:
    await activities_service.delete_comment(session, context, comment_id)
