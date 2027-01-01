"""Управление проектами и их самостоятельными обсуждениями."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import get_tenant_db_session, require_core_permission, require_core_product
from app.core.schemas import ListQuery, ListResponse
from app.core.tenant import TenantContext
from app.modules.tasks import (
    discussion_index,
    project_attention,
    project_timeline,
    projects,
    service,
)
from app.modules.tasks.models import Project
from app.modules.tasks.project_schemas import (
    ProjectCreate,
    ProjectEntryResponse,
    ProjectResponse,
    ProjectTaskInput,
    ProjectTimelineResponse,
    ProjectUpdate,
    ProjectVersion,
)
from app.modules.tasks.timeline_schemas import TaskAttention, TaskMessageCreate, TaskReadInput

router = APIRouter(
    prefix="/task-projects",
    tags=["Task projects"],
    dependencies=[Depends(require_core_product("tasks"))],
)


Session = Annotated[AsyncSession, Depends(get_tenant_db_session)]
Viewer = Annotated[TenantContext, Depends(require_core_permission("task.view"))]
Writer = Annotated[TenantContext, Depends(require_core_permission("task.manage"))]
Cursor = Annotated[int | None, Query(ge=1, le=9_223_372_036_854_775_807)]
discussion_router = APIRouter(
    prefix="/task-discussions",
    tags=["Task discussions"],
    dependencies=[Depends(require_core_product("tasks"))],
)


@discussion_router.get("", response_model=ListResponse[discussion_index.DiscussionSummary])
async def list_discussions(
    context: Viewer,
    session: Session,
    page: Annotated[ListQuery, Depends()],
    search: Annotated[str | None, Query(max_length=200)] = None,
    conversation_filter: Annotated[str, Query(pattern="^(all|unread|mentions)$")] = "all",
) -> ListResponse[discussion_index.DiscussionSummary]:
    items, total = await discussion_index.list_discussions(
        session, context, page, search, conversation_filter
    )
    return ListResponse(items=items, total=total, limit=page.limit, offset=page.offset)


async def project_response(
    session: AsyncSession, context: TenantContext, project: Project, count: int | None = None
) -> ProjectResponse:
    result = ProjectResponse.model_validate(project)
    result.task_count = (
        count
        if count is not None
        else await projects.task_count(session, context.tenant_id, project.id)
    )
    return result


@router.get("", response_model=ListResponse[ProjectResponse])
async def list_projects(
    context: Viewer,
    session: Session,
    page: Annotated[ListQuery, Depends()],
    search: Annotated[str | None, Query(max_length=200)] = None,
    include_archived: bool = False,
    conversation_filter: Annotated[str, Query(pattern="^(all|unread|mentions)$")] = "all",
) -> ListResponse[ProjectResponse]:
    rows, total = await projects.list_projects(
        session,
        context.tenant_id,
        page,
        search,
        include_archived,
        context.user_id,
        conversation_filter,
    )
    ids = [row.id for row, _ in rows]
    counts = await project_attention.summaries(session, context, ids)
    previews = await project_timeline.latest_previews(session, context.tenant_id, ids)
    items = []
    for row, count in rows:
        item = await project_response(session, context, row, count)
        item.last_entry = previews.get(row.id)
        value = counts.get(row.id, TaskAttention())
        item.unread_count = value.unread_count
        item.mention_count = value.mention_count
        items.append(item)
    return ListResponse(
        items=items,
        total=total,
        limit=page.limit,
        offset=page.offset,
    )


@router.post("", response_model=ProjectResponse, status_code=201)
async def create_project(data: ProjectCreate, context: Writer, session: Session) -> ProjectResponse:
    return await project_response(
        session, context, await projects.create_project(session, context, data)
    )


@router.get("/{project_id}", response_model=ProjectResponse)
async def get_project(project_id: UUID, context: Viewer, session: Session) -> ProjectResponse:
    return await project_response(
        session, context, await projects.require_project(session, context.tenant_id, project_id)
    )


@router.patch("/{project_id}", response_model=ProjectResponse)
async def update_project(
    project_id: UUID, data: ProjectUpdate, context: Writer, session: Session
) -> ProjectResponse:
    return await project_response(
        session, context, await projects.update_project(session, context, project_id, data)
    )


@router.post("/{project_id}/archive", response_model=ProjectResponse)
async def archive_project(
    project_id: UUID, data: ProjectVersion, context: Writer, session: Session
) -> ProjectResponse:
    return await project_response(
        session,
        context,
        await projects.archive_project(session, context, project_id, data.version, archived=True),
    )


@router.post("/{project_id}/restore", response_model=ProjectResponse)
async def restore_project(
    project_id: UUID, data: ProjectVersion, context: Writer, session: Session
) -> ProjectResponse:
    return await project_response(
        session,
        context,
        await projects.archive_project(session, context, project_id, data.version, archived=False),
    )


@router.post("/{project_id}/tasks", status_code=204)
async def attach_task(
    project_id: UUID, data: ProjectTaskInput, context: Writer, session: Session
) -> None:
    await service.set_project_by_id(session, context, data.task_id, project_id)


@router.delete("/{project_id}/tasks/{task_id}", status_code=204)
async def detach_task(project_id: UUID, task_id: UUID, context: Writer, session: Session) -> None:
    await service.lock_task_for_lifecycle(session, context.tenant_id, task_id)
    row = await service.get_task(session, context.tenant_id, task_id)
    if row[0].project_id != project_id:
        raise HTTPException(409, detail="Задача уже относится к другому проекту.")
    await service.clear_project(session, context, task_id)


@router.get("/{project_id}/timeline", response_model=ProjectTimelineResponse)
async def list_entries(
    project_id: UUID,
    context: Viewer,
    session: Session,
    before: Cursor = None,
    after: Annotated[int | None, Query(ge=0, le=9_223_372_036_854_775_807)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> ProjectTimelineResponse:
    return await project_timeline.list_entries(
        session, context, project_id, before=before, after=after, limit=limit
    )


@router.post("/{project_id}/messages", response_model=ProjectEntryResponse, status_code=201)
async def send_message(
    project_id: UUID, data: TaskMessageCreate, context: Writer, session: Session
) -> ProjectEntryResponse:
    return ProjectEntryResponse.model_validate(
        await project_timeline.send_message(session, context, project_id, data)
    )


@router.put("/{project_id}/read", response_model=TaskAttention)
async def mark_read(
    project_id: UUID, data: TaskReadInput, context: Viewer, session: Session
) -> TaskAttention:
    return await project_attention.mark_read(session, context, project_id, data.position)
