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
from app.modules.tasks import service as tasks_service
from app.modules.tasks.schemas import TaskTemplateCreate, TaskTemplateResponse, TaskTemplateUpdate
from app.platform_core.authorization.permissions import (
    PERMISSION_TASK_DELETE,
    PERMISSION_TASK_MANAGE,
    PERMISSION_TASK_VIEW,
)

router = APIRouter(
    prefix="/task-templates",
    tags=["Task templates"],
    dependencies=[Depends(require_product("tasks"))],
)


@router.get(
    "",
    response_model=ListResponse[TaskTemplateResponse],
    summary="Список шаблонов задач текущей организации",
)
async def list_task_templates(
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_TASK_VIEW))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    page: Annotated[ListQuery, Depends()],
    search: Annotated[str | None, Query(max_length=200)] = None,
) -> ListResponse[TaskTemplateResponse]:
    rows, total = await tasks_service.list_task_templates(session, context.tenant_id, page, search)
    return ListResponse(
        items=[TaskTemplateResponse.model_validate(row) for row in rows],
        total=total,
        limit=page.limit,
        offset=page.offset,
    )


@router.post(
    "",
    response_model=TaskTemplateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Создание шаблона задачи",
)
async def create_task_template(
    data: TaskTemplateCreate,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_TASK_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> TaskTemplateResponse:
    template = await tasks_service.create_task_template(session, context, data)
    return TaskTemplateResponse.model_validate(template)


@router.get(
    "/{template_id}",
    response_model=TaskTemplateResponse,
    summary="Карточка шаблона задачи",
)
async def get_task_template(
    template_id: UUID,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_TASK_VIEW))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> TaskTemplateResponse:
    template = await tasks_service.get_task_template(session, context.tenant_id, template_id)
    return TaskTemplateResponse.model_validate(template)


@router.patch(
    "/{template_id}",
    response_model=TaskTemplateResponse,
    summary="Изменение шаблона задачи",
)
async def update_task_template(
    template_id: UUID,
    data: TaskTemplateUpdate,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_TASK_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> TaskTemplateResponse:
    template = await tasks_service.update_task_template(session, context, template_id, data)
    return TaskTemplateResponse.model_validate(template)


@router.delete(
    "/{template_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Удаление шаблона задачи",
)
async def delete_task_template(
    template_id: UUID,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_TASK_DELETE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> None:
    await tasks_service.delete_task_template(session, context, template_id)
