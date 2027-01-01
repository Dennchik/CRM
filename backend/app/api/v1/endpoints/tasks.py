from typing import Annotated, Literal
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
from app.modules.tasks import attention, timeline
from app.modules.tasks import service as tasks_service
from app.modules.tasks.schemas import (
    TagResponse,
    TaskCreate,
    TaskNameInput,
    TaskPriority,
    TaskResponse,
    TaskRole,
    TaskStatus,
    TaskUpdate,
)
from app.modules.tasks.timeline_schemas import TaskTimelinePreview
from app.platform_core.authorization.permissions import (
    PERMISSION_TASK_DELETE,
    PERMISSION_TASK_MANAGE,
    PERMISSION_TASK_VIEW,
)

router = APIRouter(
    prefix="/tasks", tags=["Tasks"], dependencies=[Depends(require_product("tasks"))]
)


def _task_response(
    row: tasks_service.TaskRow, preview: TaskTimelinePreview | None = None
) -> TaskResponse:
    (
        task,
        owner_name,
        creator_name,
        deal_title,
        company_name,
        contact_name,
        lead_title,
        project_name,
        helper_ids,
        observer_ids,
        tags,
    ) = row
    response = TaskResponse.model_validate(task)
    response.last_entry = preview
    response.owner_name = owner_name
    response.creator_name = creator_name
    response.deal_title = deal_title
    response.company_name = company_name
    response.contact_name = contact_name
    response.lead_title = lead_title
    response.project_name = project_name
    response.tags = [TagResponse.model_validate(tag) for tag in tags]
    response.helper_ids = helper_ids
    response.observer_ids = observer_ids
    return response


@router.get(
    "",
    response_model=ListResponse[TaskResponse],
    summary="Список задач текущей организации",
)
async def list_tasks(
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_TASK_VIEW))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    page: Annotated[ListQuery, Depends()],
    search: Annotated[str | None, Query(max_length=200)] = None,
    status_filter: Annotated[list[TaskStatus] | None, Query(alias="status")] = None,
    priority: Annotated[TaskPriority | None, Query()] = None,
    deal_id: Annotated[UUID | None, Query()] = None,
    roles: Annotated[list[TaskRole] | None, Query()] = None,
    due_filter: Annotated[Literal["overdue", "soon"] | None, Query()] = None,
    include_archived: Annotated[bool, Query()] = False,
    project_id: Annotated[UUID | None, Query()] = None,
    conversation_filter: Annotated[Literal["all", "unread", "mentions"] | None, Query()] = None,
) -> ListResponse[TaskResponse]:
    rows, total = await tasks_service.list_tasks(
        session,
        context.tenant_id,
        page,
        search,
        status_filter,
        priority,
        deal_id,
        roles,
        context.user_id,
        due_filter,
        include_archived,
        project_id=project_id,
        conversation_filter=conversation_filter,
    )
    previews = await timeline.latest_previews(
        session, context.tenant_id, [row[0].id for row in rows]
    )
    counts = (
        await attention.summaries(session, context, [row[0].id for row in rows])
        if conversation_filter
        else {}
    )
    items = []
    for row in rows:
        item = _task_response(row, previews.get(row[0].id))
        count = counts.get(item.id)
        if count:
            item.unread_count = count.unread_count
            item.mention_count = count.mention_count
        items.append(item)
    return ListResponse(
        items=items,
        total=total,
        limit=page.limit,
        offset=page.offset,
    )


@router.post(
    "",
    response_model=TaskResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Создание задачи",
)
async def create_task(
    data: TaskCreate,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_TASK_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> TaskResponse:
    row = await tasks_service.create_task(session, context, data)
    return _task_response(row)


@router.get(
    "/{task_id}",
    response_model=TaskResponse,
    summary="Карточка задачи",
)
async def get_task(
    task_id: UUID,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_TASK_VIEW))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> TaskResponse:
    return _task_response(await tasks_service.get_task(session, context.tenant_id, task_id))


@router.patch(
    "/{task_id}",
    response_model=TaskResponse,
    summary="Изменение задачи",
)
async def update_task(
    task_id: UUID,
    data: TaskUpdate,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_TASK_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> TaskResponse:
    row = await tasks_service.update_task(session, context, task_id, data)
    return _task_response(row)


@router.delete(
    "/{task_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Удаление задачи",
)
async def delete_task(
    task_id: UUID,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_TASK_DELETE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> None:
    await tasks_service.delete_task(session, context, task_id)


@router.post("/{task_id}/archive", response_model=TaskResponse, summary="Архивирование задачи")
async def archive_task(
    task_id: UUID,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_TASK_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> TaskResponse:
    return _task_response(await tasks_service.archive_task(session, context, task_id))


@router.post("/{task_id}/restore", response_model=TaskResponse, summary="Восстановление задачи")
async def restore_task(
    task_id: UUID,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_TASK_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> TaskResponse:
    return _task_response(await tasks_service.restore_task(session, context, task_id))


@router.post(
    "/{task_id}/project",
    response_model=TaskResponse,
    summary="Назначение проекта (get-or-create по имени)",
)
async def set_task_project(
    task_id: UUID,
    data: TaskNameInput,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_TASK_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> TaskResponse:
    row = await tasks_service.set_project(session, context, task_id, data.name)
    return _task_response(row)


@router.delete(
    "/{task_id}/project",
    response_model=TaskResponse,
    summary="Снятие проекта с задачи",
)
async def clear_task_project(
    task_id: UUID,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_TASK_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> TaskResponse:
    row = await tasks_service.clear_project(session, context, task_id)
    return _task_response(row)


@router.post(
    "/{task_id}/tags",
    response_model=list[TagResponse],
    status_code=status.HTTP_201_CREATED,
    summary="Добавление тега к задаче (get-or-create по имени)",
)
async def add_task_tag(
    task_id: UUID,
    data: TaskNameInput,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_TASK_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> list[TagResponse]:
    tags = await tasks_service.add_tag(session, context, task_id, data.name)
    return [TagResponse.model_validate(tag) for tag in tags]


@router.delete(
    "/{task_id}/tags/{tag_id}",
    response_model=list[TagResponse],
    summary="Удаление тега из задачи",
)
async def remove_task_tag(
    task_id: UUID,
    tag_id: UUID,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_TASK_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> list[TagResponse]:
    tags = await tasks_service.remove_tag(session, context, task_id, tag_id)
    return [TagResponse.model_validate(tag) for tag in tags]
