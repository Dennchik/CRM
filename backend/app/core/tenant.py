from dataclasses import dataclass
from uuid import UUID

from fastapi import HTTPException, Request, status


@dataclass(frozen=True, slots=True)
class TenantContext:
    tenant_id: UUID
    user_id: UUID
    role_code: str
    user_name: str | None = None


def get_tenant_context(request: Request) -> TenantContext:
    context = getattr(request.state, "tenant_context", None)

    if not isinstance(context, TenantContext):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "code": "tenant_context_required",
                "message": "Для выполнения операции необходим подтверждённый контекст организации.",
            },
        )

    return context
