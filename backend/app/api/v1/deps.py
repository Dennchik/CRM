from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Annotated
from uuid import UUID

import jwt
from fastapi import Depends, Header, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import (
    get_core_session_factory,
    get_db_session,
    get_session_factory,
)
from app.core.security import decode_access_token
from app.core.tenant import TenantContext
from app.platform_core.identity import service as identity_service
from app.platform_core.identity.errors import InactiveUserError, TenantAccessDeniedError
from app.platform_core.identity.models import User
from app.modules.product_registry import service as product_registry_service
from app.platform_core.authorization.permissions import has_permission
from app.platform_core.database_registry.service import TenantDatabasePlacementError

bearer_scheme = HTTPBearer(auto_error=False)


async def get_core_db_session() -> AsyncIterator[AsyncSession]:
    """Open a Platform Core session; never shares an AsyncSession with Tenant DB."""
    async with get_core_session_factory()() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


async def get_core_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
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

    # Return a detached identity snapshot and release the Core connection before
    # any downstream Tenant DB dependency is opened.
    try:
        async with get_core_session_factory()() as session:
            user = await session.get(User, user_id)
            if user is None:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail={"code": "invalid_token", "message": "Токен недействителен или истёк."},
                )
            if not user.is_active:
                raise InactiveUserError()
            session.expunge(user)
            return user
    except SQLAlchemyError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "core_database_unavailable",
                "message": "Platform Core временно недоступен.",
            },
        ) from None


async def get_core_verified_tenant_context(
    request: Request,
    user: Annotated[User, Depends(get_core_current_user)],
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

    # Membership verification is a short Core-only read transaction. The
    # connection is released before get_tenant_db_session resolves its pool.
    try:
        async with get_core_session_factory()() as session:
            membership = await identity_service.get_active_membership(
                session, user.id, x_tenant_id
            )
            if membership is None:
                raise TenantAccessDeniedError()
            context = TenantContext(
                tenant_id=membership.tenant_id,
                user_id=user.id,
                role_code=membership.role_code,
                user_name=user.full_name,
            )
    except SQLAlchemyError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "core_database_unavailable",
                "message": "Platform Core временно недоступен.",
            },
        ) from None

    request.state.tenant_context = context
    return context


async def get_tenant_db_session(
    request: Request,
    context: Annotated[TenantContext, Depends(get_core_verified_tenant_context)],
) -> AsyncIterator[AsyncSession]:
    """Open Tenant DB only after Core has verified user and active Membership.

    The legacy shared DB remains the compatibility route until API migration is
    complete. With a separate Core URL configured, a ready Registry placement
    and the application-scoped TDM resolver are mandatory.
    """
    settings = get_settings()
    if not settings.core_database_url:
        async with get_session_factory()() as session:
            try:
                yield session
            except Exception:
                await session.rollback()
                raise
        return

    resolver = getattr(request.app.state, "tenant_database_resolver", None)
    if resolver is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "tenant_database_unavailable",
                "message": "Маршрутизация Tenant DB ещё не готова.",
            },
        )

    try:
        session_factory = await resolver.get_session_factory(context)
    except (
        TenantDatabasePlacementError,
        RuntimeError,
        PermissionError,
        ValueError,
        SQLAlchemyError,
    ):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "tenant_database_unavailable",
                "message": "База данных организации временно недоступна.",
            },
        ) from None

    async with session_factory() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


async def get_legacy_db_session_if_enabled() -> AsyncIterator[AsyncSession | None]:
    """Open the legacy session only in monolithic mode; Core workflows need no Tenant connection."""
    if get_settings().core_database_url:
        yield None
        return
    async with get_session_factory()() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


async def get_legacy_db_session() -> AsyncIterator[AsyncSession]:
    """Compatibility-only session; refuses access after Core/Tenant routing is enabled."""
    if get_settings().core_database_url:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "api_endpoint_not_migrated",
                "message": "Этот API-сценарий ещё не переведён на раздельные Core/Tenant транзакции.",
            },
        )
    async with get_session_factory()() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


# Legacy dependencies remain for endpoints that have not yet been migrated.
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

    membership = await identity_service.get_active_membership(session, user.id, x_tenant_id)
    if membership is None:
        raise TenantAccessDeniedError()

    context = TenantContext(
        tenant_id=membership.tenant_id,
        user_id=user.id,
        role_code=membership.role_code,
        user_name=user.full_name,
    )
    request.state.tenant_context = context
    return context


def require_core_permission(permission: str) -> Callable[[TenantContext], TenantContext]:
    def dependency(
        context: Annotated[TenantContext, Depends(get_core_verified_tenant_context)],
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


def require_core_product(product_code: str) -> Callable[..., Awaitable[TenantContext]]:
    """Core verifies Membership; product state is read from the routed Tenant DB."""

    async def dependency(
        context: Annotated[TenantContext, Depends(get_core_verified_tenant_context)],
        session: Annotated[AsyncSession, Depends(get_tenant_db_session)],
    ) -> TenantContext:
        await product_registry_service.ensure_product_active(
            session, context.tenant_id, product_code
        )
        return context

    return dependency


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
