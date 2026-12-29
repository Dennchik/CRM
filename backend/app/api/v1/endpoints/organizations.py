from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.api.v1.deps import (
    get_core_db_session as get_core_session,
)
from app.api.v1.deps import (
    get_legacy_db_session_if_enabled,
)
from app.api.v1.deps import (
    get_tenant_db_session as get_db_session,
)
from app.api.v1.deps import (
    require_core_permission as require_permission,
)
from app.application.identity_access.deactivate_core_member import deactivate_core_member
from app.core.config import get_settings
from app.core.tenant import TenantContext
from app.modules.identity_access.avatar import load_avatar
from app.modules.identity_access.membership_lifecycle import (
    deactivate_membership,
    list_deactivation_notices,
    process_deactivation_assignment,
)
from app.modules.identity_access.schemas import (
    MembershipAssignmentProcessRequest,
    MembershipDeactivationAssignmentResponse,
    MembershipDeactivationNoticeResponse,
    OrganizationResponse,
)
from app.platform_core.authorization.permissions import (
    PERMISSION_MEMBERSHIP_MANAGE,
    PERMISSION_ORGANIZATION_VIEW,
)
from app.platform_core.database_registry.service import (
    TenantDatabasePlacementError,
)
from app.platform_core.identity import service as identity_service
from app.platform_core.identity.models import Organization
from app.platform_core.identity.schemas import OrganizationMemberResponse

router = APIRouter(prefix="/organizations", tags=["Organizations"])


@router.get(
    "/members",
    response_model=list[OrganizationMemberResponse],
    summary="Активные сотрудники текущей организации",
)
async def list_organization_members(
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_ORGANIZATION_VIEW))],
    session: Annotated[AsyncSession, Depends(get_core_session)],
) -> list[OrganizationMemberResponse]:
    return await identity_service.list_organization_members(session, context.tenant_id)


@router.get(
    "/members/{user_id}/avatar",
    summary="Фотография сотрудника организации",
)
async def member_avatar(
    user_id: UUID,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_ORGANIZATION_VIEW))],
    session: Annotated[AsyncSession, Depends(get_core_session)],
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
    session: Annotated[AsyncSession, Depends(get_core_session)],
) -> OrganizationResponse:
    organization = await session.get(Organization, context.tenant_id)
    if organization is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "organization_not_found", "message": "Организация не найдена."},
        )
    return OrganizationResponse.model_validate(organization)


@router.post(
    "/members/{user_id}/deactivate",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Деактивировать членство с сохранением назначений",
)
async def deactivate_organization_member(
    user_id: UUID,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_MEMBERSHIP_MANAGE))],
    session: Annotated[AsyncSession | None, Depends(get_legacy_db_session_if_enabled)],
    core_session: Annotated[AsyncSession, Depends(get_core_session)],
) -> None:
    if user_id == context.user_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "self_deactivation_forbidden",
                "message": "Нельзя деактивировать собственное членство.",
            },
        )
    if not get_settings().core_database_url:
        if session is None:
            raise RuntimeError("Legacy registration session was not provided.")
        await deactivate_membership(session, context.tenant_id, context.user_id, user_id)
        return

    try:
        await deactivate_core_member(core_session, context, user_id)
    except TenantDatabasePlacementError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "tenant_database_unavailable",
                "message": "Деактивация участника ожидает готовую Tenant DB.",
            },
        ) from None


@router.get(
    "/membership-deactivation-notices",
    response_model=list[MembershipDeactivationNoticeResponse],
    summary="Уведомления о назначениях деактивированных сотрудников",
)
async def membership_deactivation_notices(
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_MEMBERSHIP_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> list[MembershipDeactivationNoticeResponse]:
    rows = await list_deactivation_notices(session, context.tenant_id)
    return [
        MembershipDeactivationNoticeResponse(
            id=notice.id,
            member_name=notice.member_name,
            status=notice.status,
            created_at=notice.created_at,
            resolved_at=notice.resolved_at,
            assignments=[
                MembershipDeactivationAssignmentResponse.model_validate(assignment)
                for assignment in assignments
            ],
        )
        for notice, assignments in rows
    ]


@router.post(
    "/membership-deactivation-notices/{notice_id}/assignments/{assignment_id}/process",
    response_model=MembershipDeactivationNoticeResponse,
    summary="Переназначить или снять сохранённое назначение",
)
async def process_membership_deactivation_assignment(
    notice_id: UUID,
    assignment_id: UUID,
    data: MembershipAssignmentProcessRequest,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_MEMBERSHIP_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    core_session: Annotated[AsyncSession, Depends(get_core_session)],
) -> MembershipDeactivationNoticeResponse:
    notice = await process_deactivation_assignment(
        session,
        context.tenant_id,
        context.user_id,
        notice_id,
        assignment_id,
        data.new_assignee_id,
        core_session=core_session,
    )
    rows = await list_deactivation_notices(session, context.tenant_id)
    assignments = next(items for item, items in rows if item.id == notice.id)
    return MembershipDeactivationNoticeResponse(
        id=notice.id,
        member_name=notice.member_name,
        status=notice.status,
        created_at=notice.created_at,
        resolved_at=notice.resolved_at,
        assignments=[
            MembershipDeactivationAssignmentResponse.model_validate(item) for item in assignments
        ],
    )
