from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import require_permission
from app.core.database import get_db_session
from app.core.tenant import TenantContext
from app.modules.audit import service as audit_service
from app.modules.audit.schemas import AuditLogListResponse, AuditLogResponse
from app.modules.identity_access.permissions import PERMISSION_AUDIT_VIEW

router = APIRouter(prefix="/audit", tags=["Audit"])


@router.get(
    "/logs",
    response_model=AuditLogListResponse,
    summary="Журнал аудита текущей организации",
)
async def list_logs(
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_AUDIT_VIEW))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AuditLogListResponse:
    items, total = await audit_service.list_for_tenant(session, context.tenant_id, limit, offset)
    return AuditLogListResponse(
        items=[AuditLogResponse.model_validate(item) for item in items],
        total=total,
    )
