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
from app.modules.deals import service as deals_service
from app.modules.deals.models import Pipeline, PipelineStage
from app.modules.deals.schemas import (
    PipelineCreate,
    PipelineResponse,
    PipelineStageCreate,
    PipelineStageResponse,
    PipelineStageUpdate,
    PipelineUpdate,
)
from app.platform_core.authorization.permissions import (
    PERMISSION_DEAL_DELETE,
    PERMISSION_DEAL_MANAGE,
    PERMISSION_DEAL_VIEW,
)

router = APIRouter(
    prefix="/pipelines", tags=["Pipelines"], dependencies=[Depends(require_product("crm"))]
)


def _pipeline_response(pipeline: Pipeline, stages: list[PipelineStage]) -> PipelineResponse:
    response = PipelineResponse.model_validate(pipeline)
    response.stages = [PipelineStageResponse.model_validate(stage) for stage in stages]
    return response


@router.get(
    "",
    response_model=ListResponse[PipelineResponse],
    summary="Список воронок текущей организации",
)
async def list_pipelines(
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_DEAL_VIEW))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    page: Annotated[ListQuery, Depends()],
    search: Annotated[str | None, Query(max_length=200)] = None,
) -> ListResponse[PipelineResponse]:
    pipelines, grouped, total = await deals_service.list_pipelines(
        session, context.tenant_id, page, search
    )
    return ListResponse(
        items=[
            _pipeline_response(pipeline, grouped.get(pipeline.id, [])) for pipeline in pipelines
        ],
        total=total,
        limit=page.limit,
        offset=page.offset,
    )


@router.post(
    "",
    response_model=PipelineResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Создание воронки",
)
async def create_pipeline(
    data: PipelineCreate,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_DEAL_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> PipelineResponse:
    pipeline, stages = await deals_service.create_pipeline(session, context, data)
    return _pipeline_response(pipeline, stages)


@router.get(
    "/{pipeline_id}",
    response_model=PipelineResponse,
    summary="Карточка воронки с этапами",
)
async def get_pipeline(
    pipeline_id: UUID,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_DEAL_VIEW))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> PipelineResponse:
    pipeline, stages = await deals_service.get_pipeline(session, context.tenant_id, pipeline_id)
    return _pipeline_response(pipeline, stages)


@router.patch(
    "/{pipeline_id}",
    response_model=PipelineResponse,
    summary="Переименование воронки",
)
async def update_pipeline(
    pipeline_id: UUID,
    data: PipelineUpdate,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_DEAL_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> PipelineResponse:
    pipeline, stages = await deals_service.update_pipeline(session, context, pipeline_id, data.name)
    return _pipeline_response(pipeline, stages)


@router.delete(
    "/{pipeline_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Удаление воронки",
)
async def delete_pipeline(
    pipeline_id: UUID,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_DEAL_DELETE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> None:
    await deals_service.delete_pipeline(session, context, pipeline_id)


@router.post(
    "/{pipeline_id}/stages",
    response_model=PipelineStageResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Добавление этапа воронки",
)
async def add_stage(
    pipeline_id: UUID,
    data: PipelineStageCreate,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_DEAL_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> PipelineStageResponse:
    stage = await deals_service.add_stage(session, context, pipeline_id, data.name, data.outcome)
    return PipelineStageResponse.model_validate(stage)


@router.patch(
    "/{pipeline_id}/stages/{stage_id}",
    response_model=PipelineStageResponse,
    summary="Изменение этапа воронки",
)
async def update_stage(
    pipeline_id: UUID,
    stage_id: UUID,
    data: PipelineStageUpdate,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_DEAL_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> PipelineStageResponse:
    stage = await deals_service.update_stage(session, context, pipeline_id, stage_id, data)
    return PipelineStageResponse.model_validate(stage)


@router.delete(
    "/{pipeline_id}/stages/{stage_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Удаление этапа воронки",
)
async def delete_stage(
    pipeline_id: UUID,
    stage_id: UUID,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_DEAL_DELETE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> None:
    await deals_service.delete_stage(session, context, pipeline_id, stage_id)
