from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import (
    get_tenant_db_session as get_db_session,
    require_core_permission as require_permission,
)
from app.core.schemas import ListQuery, ListResponse
from app.core.tenant import TenantContext
from app.modules.relationships import history as relationships_history
from app.modules.relationships import service as relationships_service
from app.modules.relationships.schemas import (
    EntityReference,
    RelationshipCreate,
    RelationshipDefinitionResponse,
    RelationshipLifecycleHistoryResponse,
    RelationshipPolicyResponse,
    RelationshipPolicyUpdate,
    RelationshipResponse,
)
from app.platform_core.authorization.permissions import (
    PERMISSION_RELATIONSHIP_MANAGE,
    PERMISSION_RELATIONSHIP_POLICY_MANAGE,
    PERMISSION_RELATIONSHIP_VIEW,
)

router = APIRouter(tags=["Relationships"])


@router.get(
    "/relationships",
    response_model=ListResponse[RelationshipResponse],
    summary="Связи объекта с другими продуктами",
)
async def list_relationships(
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_RELATIONSHIP_VIEW))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    product_code: Annotated[str, Query(min_length=1, max_length=64)],
    entity_type: Annotated[str, Query(min_length=1, max_length=64)],
    entity_id: UUID,
    page: Annotated[ListQuery, Depends()],
    relation_code: Annotated[str | None, Query(max_length=100)] = None,
    direction: Literal["outgoing", "incoming", "both"] = "both",
) -> ListResponse[RelationshipResponse]:
    items, total = await relationships_service.list_relationships(
        session,
        context,
        EntityReference(
            product_code=product_code,
            entity_type=entity_type,
            entity_id=entity_id,
        ),
        page,
        relation_code,
        direction,
    )
    return ListResponse(items=items, total=total, limit=page.limit, offset=page.offset)


@router.get(
    "/relationship-lifecycle-history",
    response_model=ListResponse[RelationshipLifecycleHistoryResponse],
    summary="История жизненного цикла межпродуктовых отношений",
)
async def list_relationship_lifecycle_history(
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_RELATIONSHIP_VIEW))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    product_code: Annotated[str, Query(min_length=1, max_length=64)],
    entity_type: Annotated[str, Query(min_length=1, max_length=64)],
    entity_id: UUID,
    page: Annotated[ListQuery, Depends()],
) -> ListResponse[RelationshipLifecycleHistoryResponse]:
    items, total = await relationships_history.list_lifecycle_history(
        session,
        context,
        EntityReference(
            product_code=product_code,
            entity_type=entity_type,
            entity_id=entity_id,
        ),
        page,
    )
    return ListResponse(items=items, total=total, limit=page.limit, offset=page.offset)


@router.post(
    "/relationships",
    response_model=RelationshipResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Создание межпродуктовой связи",
)
async def create_relationship(
    data: RelationshipCreate,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_RELATIONSHIP_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> RelationshipResponse:
    return await relationships_service.create_relationship(session, context, data)


@router.delete(
    "/relationships/{relationship_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Удаление межпродуктовой связи",
)
async def delete_relationship(
    relationship_id: UUID,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_RELATIONSHIP_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> None:
    await relationships_service.delete_relationship(session, context, relationship_id)


@router.post(
    "/relationships/{relationship_id}/restore",
    response_model=RelationshipResponse,
    summary="Восстановление generic-связи после восстановления её объектов",
)
async def restore_relationship(
    relationship_id: UUID,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_RELATIONSHIP_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> RelationshipResponse:
    return await relationships_history.restore_relationship(session, context, relationship_id)


@router.get(
    "/relationship-definitions",
    response_model=list[RelationshipDefinitionResponse],
    summary="Доступные типы отношений для объекта",
)
async def list_relationship_definitions(
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_RELATIONSHIP_VIEW))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    product_code: Annotated[str, Query(min_length=1, max_length=64)],
    entity_type: Annotated[str, Query(min_length=1, max_length=64)],
    entity_id: UUID,
) -> list[RelationshipDefinitionResponse]:
    return await relationships_service.list_relationship_definitions(
        session,
        context,
        EntityReference(
            product_code=product_code,
            entity_type=entity_type,
            entity_id=entity_id,
        ),
    )


@router.get(
    "/relationship-policies",
    response_model=list[RelationshipPolicyResponse],
    summary="Политики межпродуктовых отношений организации",
)
async def list_relationship_policies(
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_RELATIONSHIP_VIEW))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> list[RelationshipPolicyResponse]:
    return await relationships_service.list_relationship_policies(session, context)


@router.put(
    "/relationship-policies/{relation_code}",
    response_model=RelationshipPolicyResponse,
    summary="Включение или отключение типа межпродуктовой связи",
)
async def update_relationship_policy(
    relation_code: str,
    data: RelationshipPolicyUpdate,
    context: Annotated[
        TenantContext, Depends(require_permission(PERMISSION_RELATIONSHIP_POLICY_MANAGE))
    ],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> RelationshipPolicyResponse:
    return await relationships_service.update_relationship_policy(
        session, context, relation_code, data.is_enabled
    )
