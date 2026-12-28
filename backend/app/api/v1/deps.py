from collections.abc import Awaitable, Callable
from typing import Annotated
from uuid import UUID

import jwt
from fastapi import Depends, Header, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db_session
from app.core.security import decode_access_token
from app.core.tenant import TenantContext
from app.modules.identity_access.errors import InactiveUserError, TenantAccessDeniedError
from app.modules.identity_access.models import User
from app.modules.identity_access.service import get_active_membership
from app.modules.product_registry import service as product_registry_service
from app.platform_core.authorization.permissions import has_permission

bearer_scheme = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> User:
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "not_authenticated", "message": "Требуется аутентификация."},
        )

    try:
        user_id = decode_access_token(credentials.credentials)
    except (jwt.PyJWTError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "invalid_token", "message": "Токен недействителен или истёк."},
        ) from None

    user = await session.get(User, user_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "invalid_token", "message": "Токен недействителен или истёк."},
        )
    if not user.is_active:
        raise InactiveUserError()

    return user


async def get_verified_tenant_context(
    request: Request,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    x_tenant_id: Annotated[UUID | None, Header(alias="X-Tenant-ID")] = None,
) -> TenantContext:
    if x_tenant_id is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "code": "tenant_context_required",
                "message": "Для выполнения операции необходим подтверждённый контекст организации.",
            },
        )

    membership = await get_active_membership(session, user.id, x_tenant_id)
    if membership is None:
        raise TenantAccessDeniedError()

    context = TenantContext(
        tenant_id=membership.tenant_id,
        user_id=user.id,
        role_code=membership.role_code,
    )
    request.state.tenant_context = context
    return context


def require_permission(permission: str) -> Callable[[TenantContext], TenantContext]:
    def dependency(
        context: Annotated[TenantContext, Depends(get_verified_tenant_context)],
    ) -> TenantContext:
        if not has_permission(context.role_code, permission):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={
                    "code": "permission_denied",
                    "message": "Недостаточно прав для выполнения операции.",
                },
            )
        return context

    return dependency


def require_product(product_code: str) -> Callable[..., Awaitable[TenantContext]]:
    """Блокирует API продукта, пока продукт не активен в подтверждённой организации."""

    async def dependency(
        context: Annotated[TenantContext, Depends(get_verified_tenant_context)],
        session: Annotated[AsyncSession, Depends(get_db_session)],
    ) -> TenantContext:
        await product_registry_service.ensure_product_active(
            session, context.tenant_id, product_code
        )
        return context

    return dependency
