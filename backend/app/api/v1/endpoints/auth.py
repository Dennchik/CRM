from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import get_current_user
from app.core.database import get_db_session
from app.core.rate_limit import rate_limit
from app.core.security import create_access_token
from app.modules.identity_access.models import User
from app.modules.identity_access.schemas import (
    LoginRequest,
    MeResponse,
    RegisterRequest,
    TokenResponse,
)
from app.modules.identity_access.service import (
    authenticate,
    list_memberships,
    register_organization,
)

router = APIRouter(prefix="/auth", tags=["Auth"])


@router.post(
    "/register",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Регистрация организации и пользователя-владельца",
    dependencies=[Depends(rate_limit("auth.register", 5, 300))],
)
async def register(
    data: RegisterRequest,
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> TokenResponse:
    user = await register_organization(session, data)
    return TokenResponse(access_token=create_access_token(user.id))


@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Вход по email и паролю",
    dependencies=[Depends(rate_limit("auth.login", 10, 300))],
)
async def login(
    data: LoginRequest,
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> TokenResponse:
    user = await authenticate(session, data.email, data.password)
    return TokenResponse(access_token=create_access_token(user.id))


@router.get("/me", response_model=MeResponse, summary="Текущий пользователь и его членство")
async def me(
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> MeResponse:
    memberships = await list_memberships(session, user.id)
    return MeResponse(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        memberships=memberships,
    )
