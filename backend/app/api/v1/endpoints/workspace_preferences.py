"""Рабочий стол текущего участника: идентичность берётся только из проверенной сессии."""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import get_core_db_session, require_core_permission
from app.core.tenant import TenantContext
from app.platform_core.ui_preferences import workspace

router = APIRouter(prefix="/platform/workspace-preferences", tags=["Workspace preferences"])
Session = Annotated[AsyncSession, Depends(get_core_db_session)]
Member = Annotated[TenantContext, Depends(require_core_permission("organization.view"))]


@router.get("", response_model=workspace.WorkspaceResponse)
async def read_workspace(context: Member, session: Session) -> workspace.WorkspaceResponse:
    return await workspace.read_workspace(session, context)


@router.put("", response_model=workspace.WorkspaceResponse)
async def save_workspace(
    data: workspace.WorkspaceUpdate, context: Member, session: Session
) -> workspace.WorkspaceResponse:
    return await workspace.save_workspace(session, context, data)
