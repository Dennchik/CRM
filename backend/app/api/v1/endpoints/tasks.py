from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import require_permission
from app.core.database import get_db_session
from app.core.schemas import ListQuery, ListResponse
from app.core.tenant import TenantContext
from app.modules.identity_access.permissions import (
    PERMISSION_TASK_DELETE,
    PERMISSION_TASK_MANAGE,
    PERMISSION_TASK_VIEW,
)
from app.modules.tasks import service as tasks_service
from app.modules.tasks.schemas import (
    TaskCreate,
    TaskPriority,
    TaskResponse,
    TaskRole,
    TaskStatus,
    TaskUpdate,
)

router = APIRouter(prefix="/tasks", tags=["Tasks"])


def _task_response(row: tasks_service.TaskRow) -> TaskResponse:
    (
        task,
        owner_name,
        creator_name,
        deal_title,
        company_name,
        contact_name,
        lead_title,
        helper_ids,
        observer_ids,
    ) = row
    response = TaskResponse.model_validate(task)
    response.owner_name = owner_name
    response.creator_name = creator_name
    response.deal_title = deal_title
    response.company_name = company_name
    response.contact_name = contact_name
    response.lead_title = lead_title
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
    )
    return ListResponse(
        items=[_task_response(row) for row in rows],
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
