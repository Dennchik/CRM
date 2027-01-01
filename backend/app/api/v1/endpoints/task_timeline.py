"""Переписка задач использует продуктовые права и проверенный контекст организации."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import get_tenant_db_session, require_core_permission, require_core_product
from app.core.tenant import TenantContext
from app.modules.tasks import timeline
from app.modules.tasks.timeline_schemas import (
    TaskMessageCreate,
    TaskTimelineEntryResponse,
    TaskTimelineResponse,
)

router = APIRouter(
    prefix="/tasks", tags=["Task timeline"], dependencies=[Depends(require_core_product("tasks"))]
)
Session = Annotated[AsyncSession, Depends(get_tenant_db_session)]
Viewer = Annotated[TenantContext, Depends(require_core_permission("task.view"))]
Writer = Annotated[TenantContext, Depends(require_core_permission("task.manage"))]


@router.get("/{task_id}/timeline", response_model=TaskTimelineResponse)
async def list_entries(
    task_id: UUID,
    context: Viewer,
    session: Session,
    before: Annotated[int | None, Query(ge=1, le=9_223_372_036_854_775_807)] = None,
    after: Annotated[int | None, Query(ge=0, le=9_223_372_036_854_775_807)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> TaskTimelineResponse:
    return await timeline.list_entries(
        session, context, task_id, before=before, after=after, limit=limit
    )


@router.post("/{task_id}/messages", response_model=TaskTimelineEntryResponse, status_code=201)
async def send_message(
    task_id: UUID,
    data: TaskMessageCreate,
    context: Writer,
    session: Session,
) -> TaskTimelineEntryResponse:
    return TaskTimelineEntryResponse.model_validate(
        await timeline.send_message(session, context, task_id, data)
    )
