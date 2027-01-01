"""Настройки представлений не предоставляют доступа к бизнес-объектам."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import get_core_db_session, require_core_permission
from app.core.tenant import TenantContext
from app.platform_core.ui_preferences import views

router = APIRouter(prefix="/platform/list-views", tags=["List views"])
Session = Annotated[AsyncSession, Depends(get_core_db_session)]
Viewer = Annotated[TenantContext, Depends(require_core_permission("organization.view"))]


@router.get("/{resource}", response_model=views.ViewList)
async def read(resource: str, context: Viewer, session: Session) -> views.ViewList:
    return await views.list_views(session, context, resource)


@router.post("/{resource}", response_model=views.ViewResponse, status_code=201)
async def create(
    resource: str, data: views.ViewCreate, context: Viewer, session: Session
) -> views.ViewResponse:
    return await views.create_view(session, context, resource, data)


@router.put("/{resource}/{view_id}", response_model=views.ViewResponse)
async def update(
    resource: str, view_id: UUID, data: views.ViewUpdate, context: Viewer, session: Session
) -> views.ViewResponse | None:
    return await views.mutate_view(session, context, resource, view_id, data.expected_version, data)


@router.delete("/{resource}/{view_id}", status_code=204)
async def remove(
    resource: str,
    view_id: UUID,
    context: Viewer,
    session: Session,
    expected_version: Annotated[int, Query(strict=False, ge=1)],
) -> Response:
    await views.mutate_view(session, context, resource, view_id, expected_version, None)
    return Response(status_code=204)
