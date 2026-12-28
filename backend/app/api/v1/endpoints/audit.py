from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import (
    get_tenant_db_session as get_db_session,
    require_core_permission as require_permission,
)
from app.core.schemas import ListQuery, ListResponse
from app.core.tenant import TenantContext
from app.modules.audit import service as audit_service
from app.modules.audit.schemas import AuditLogResponse
from app.platform_core.authorization.permissions import PERMISSION_AUDIT_VIEW

router = APIRouter(prefix="/audit", tags=["Audit"])


@router.get(
    "/logs",
    response_model=ListResponse[AuditLogResponse],
    summary="Журнал аудита текущей организации",
)
async def list_logs(
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_AUDIT_VIEW))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    page: Annotated[ListQuery, Depends()],
    action: Annotated[str | None, Query(max_length=64)] = None,
) -> ListResponse[AuditLogResponse]:
    items, total = await audit_service.list_for_tenant(session, context.tenant_id, page, action)
    return ListResponse(
        items=[AuditLogResponse.model_validate(item) for item in items],
        total=total,
        limit=page.limit,
        offset=page.offset,
    )
