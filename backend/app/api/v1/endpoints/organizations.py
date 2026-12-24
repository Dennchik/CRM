from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.api.v1.deps import require_permission
from app.core.database import get_db_session
from app.core.tenant import TenantContext
from app.modules.identity_access import service as identity_service
from app.modules.identity_access.avatar import load_avatar
from app.modules.identity_access.models import Organization
from app.modules.identity_access.permissions import PERMISSION_ORGANIZATION_VIEW
from app.modules.identity_access.schemas import (
    OrganizationMemberResponse,
    OrganizationResponse,
)

router = APIRouter(prefix="/organizations", tags=["Organizations"])


@router.get(
    "/members",
    response_model=list[OrganizationMemberResponse],
    summary="Активные сотрудники текущей организации",
)
async def list_organization_members(
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_ORGANIZATION_VIEW))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> list[OrganizationMemberResponse]:
    return await identity_service.list_organization_members(session, context.tenant_id)


@router.get(
    "/members/{user_id}/avatar",
    summary="Фотография сотрудника организации",
)
async def member_avatar(
    user_id: UUID,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_ORGANIZATION_VIEW))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> Response:
    avatar_key = await identity_service.get_member_avatar_key(session, context.tenant_id, user_id)
    if not avatar_key:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Фотография не загружена."
        )
    try:
        image = await run_in_threadpool(load_avatar, avatar_key)
    except FileNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Фотография не найдена."
        ) from None
    return Response(
        image, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=300"}
    )


@router.get(
    "/current",
    response_model=OrganizationResponse,
    summary="Организация текущего подтверждённого контекста",
)
async def current_organization(
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_ORGANIZATION_VIEW))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> OrganizationResponse:
    organization = await session.get(Organization, context.tenant_id)
    if organization is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "organization_not_found", "message": "Организация не найдена."},
        )
    return OrganizationResponse.model_validate(organization)
