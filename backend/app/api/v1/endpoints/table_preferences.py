"""Общие представления доступны только в проверенной организации."""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import get_core_db_session, require_core_permission
from app.core.tenant import TenantContext
from app.platform_core.ui_preferences import service

router = APIRouter(prefix="/platform/table-preferences", tags=["Table preferences"])
Session = Annotated[AsyncSession, Depends(get_core_db_session)]
Viewer = Annotated[TenantContext, Depends(require_core_permission("organization.view"))]
Manager = Annotated[TenantContext, Depends(require_core_permission("organization.manage"))]


@router.get("/{table_key}", response_model=service.PreferenceResponse)
async def read_preferences(table_key: str, context: Viewer, session: Session) -> service.PreferenceResponse:
    return await service.read_preferences(session, context, table_key)


@router.put("/{table_key}", response_model=service.PreferenceResponse)
async def save_preferences(
    table_key: str, data: service.PreferenceUpdate, context: Manager, session: Session
) -> service.PreferenceResponse:
    return await service.save_preferences(session, context, table_key, data)
