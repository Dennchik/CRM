"""Существующие проекты задач: публичный список для рабочего пространства."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import get_tenant_db_session, require_core_permission, require_core_product
from app.core.schemas import ListQuery, ListResponse
from app.core.tenant import TenantContext
from app.modules.tasks import projects as projects_service

router = APIRouter(
    prefix="/task-projects",
    tags=["Task projects"],
    dependencies=[Depends(require_core_product("tasks"))],
)


class ProjectResponse(BaseModel):
    id: UUID
    name: str
    task_count: int
    updated_at: datetime


@router.get("", response_model=ListResponse[ProjectResponse])
async def list_projects(
    context: Annotated[TenantContext, Depends(require_core_permission("task.view"))],
    session: Annotated[AsyncSession, Depends(get_tenant_db_session)],
    page: Annotated[ListQuery, Depends()],
    search: Annotated[str | None, Query(max_length=200)] = None,
) -> ListResponse[ProjectResponse]:
    rows, total = await projects_service.list_projects(session, context.tenant_id, page, search)
    return ListResponse(
        items=[
            ProjectResponse(
                id=project.id, name=project.name, task_count=count, updated_at=project.updated_at
            )
            for project, count in rows
        ],
        total=total,
        limit=page.limit,
        offset=page.offset,
    )
