from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.api.v1.deps import get_current_user, get_verified_tenant_context
from app.application.identity_access.register_organization import register_organization
from app.core.config import get_settings
from app.core.database import get_db_session
from app.core.rate_limit import rate_limit
from app.core.security import create_access_token
from app.core.tenant import TenantContext
from app.modules.identity_access.avatar import (
    MAX_UPLOAD_BYTES,
    InvalidAvatarError,
    delete_avatar,
    load_avatar,
    prepare_avatar,
    save_avatar,
)
from app.modules.identity_access.models import User
from app.modules.identity_access.schemas import (
    LoginRequest,
    MeResponse,
    PresenceResponse,
    ProfileUpdate,
    RegisterRequest,
    TokenResponse,
)
from app.modules.identity_access.service import (
    authenticate,
    get_active_membership,
    is_online,
    list_memberships,
    revoke_session,
    rotate_session,
    update_presence,
    update_profile,
)

router = APIRouter(prefix="/auth", tags=["Auth"])

REFRESH_COOKIE = "crystal_refresh"
REFRESH_COOKIE_PATH = "/api/v1/auth"
# Несекретная метка наличия сессии: клиент проверяет её перед refresh,
# чтобы не слать заведомо лишние запросы после выхода и у гостей.
HINT_COOKIE = "crystal_session_hint"
HINT_COOKIE_PATH = "/"


def _set_refresh_cookie(response: Response, token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        REFRESH_COOKIE,
        token,
        max_age=settings.refresh_token_expire_days * 86400,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
        path=REFRESH_COOKIE_PATH,
    )
    response.set_cookie(
        HINT_COOKIE,
        "1",
        max_age=settings.refresh_token_expire_days * 86400,
        httponly=False,
        secure=settings.cookie_secure,
        samesite="strict",
        path=HINT_COOKIE_PATH,
    )


def _clear_refresh_cookie(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(
        REFRESH_COOKIE,
        path=REFRESH_COOKIE_PATH,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
    )
    response.delete_cookie(
        HINT_COOKIE,
        path=HINT_COOKIE_PATH,
        httponly=False,
        secure=settings.cookie_secure,
        samesite="strict",
    )


def _require_ajax(x_requested_with: str | None) -> None:
    # Cookie-эндпоинты защищены SameSite=Strict; кастомный заголовок дополнительно
    # требует CORS-preflight для кросс-доменных запросов.
    if x_requested_with != "XMLHttpRequest":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "csrf_protection", "message": "Запрос отклонён защитой от CSRF."},
        )


@router.post(
    "/register",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Регистрация организации и пользователя-владельца",
    dependencies=[Depends(rate_limit("auth.register", 5, 300))],
)
async def register(
    data: RegisterRequest,
    response: Response,
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> TokenResponse:
    user, refresh_token = await register_organization(session, data)
    _set_refresh_cookie(response, refresh_token)
    return TokenResponse(access_token=create_access_token(user.id))


@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Вход по email и паролю",
    dependencies=[Depends(rate_limit("auth.login", 10, 300))],
)
async def login(
    data: LoginRequest,
    response: Response,
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> TokenResponse:
    user, refresh_token = await authenticate(session, data.email, data.password)
    _set_refresh_cookie(response, refresh_token)
    return TokenResponse(access_token=create_access_token(user.id))


@router.post(
    "/refresh",
    response_model=TokenResponse,
    summary="Обновление access-токена по refresh-cookie с ротацией",
    dependencies=[Depends(rate_limit("auth.refresh", 60, 300))],
)
async def refresh(
    request: Request,
    response: Response,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    x_requested_with: Annotated[str | None, Header(alias="X-Requested-With")] = None,
) -> TokenResponse:
    _require_ajax(x_requested_with)
    token = request.cookies.get(REFRESH_COOKIE)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "invalid_refresh", "message": "Сессия недействительна или истекла."},
        )
    user, new_token = await rotate_session(session, token)
    _set_refresh_cookie(response, new_token)
    return TokenResponse(access_token=create_access_token(user.id))


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Выход: отзыв семьи сессий и очистка refresh-cookie",
)
async def logout(
    request: Request,
    response: Response,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    x_requested_with: Annotated[str | None, Header(alias="X-Requested-With")] = None,
) -> None:
    _require_ajax(x_requested_with)
    token = request.cookies.get(REFRESH_COOKIE)
    if token:
        await revoke_session(session, token)
    _clear_refresh_cookie(response)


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
        first_name=user.first_name,
        last_name=user.last_name,
        middle_name=user.middle_name,
        gender=user.gender,
        notification_language=user.notification_language,
        has_avatar=bool(user.avatar_key),
        memberships=memberships,
    )


@router.patch("/profile", response_model=MeResponse, summary="Изменить свой профиль")
async def edit_profile(
    data: ProfileUpdate,
    user: Annotated[User, Depends(get_current_user)],
    context: Annotated[TenantContext, Depends(get_verified_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> MeResponse:
    membership = await get_active_membership(session, user.id, context.tenant_id)
    if membership is None:
        raise HTTPException(status_code=403, detail="Нет доступа к организации.")
    await update_profile(session, user, membership, data)
    return await me(user, session)


@router.get("/avatar", summary="Фотография текущего пользователя")
async def get_avatar(user: Annotated[User, Depends(get_current_user)]) -> Response:
    if not user.avatar_key:
        raise HTTPException(status_code=404, detail="Фотография не загружена.")
    try:
        image = await run_in_threadpool(load_avatar, user.avatar_key)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Фотография не найдена.") from None
    return Response(image, media_type="image/jpeg", headers={"Cache-Control": "private, no-store"})


@router.put("/avatar", response_model=MeResponse, summary="Загрузить фотографию профиля")
async def put_avatar(
    request: Request,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> MeResponse:
    chunks = bytearray()
    async for chunk in request.stream():
        chunks.extend(chunk)
        if len(chunks) > MAX_UPLOAD_BYTES:
            raise HTTPException(
                status_code=413, detail="Размер изображения должен быть не больше 10 МБ."
            )
    try:
        image = await run_in_threadpool(prepare_avatar, bytes(chunks))
    except InvalidAvatarError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    old_key = user.avatar_key
    new_key = await run_in_threadpool(save_avatar, user.id, image)
    try:
        user.avatar_key = new_key
        await session.commit()
    except Exception:
        await run_in_threadpool(delete_avatar, new_key)
        raise
    if old_key:
        try:
            await run_in_threadpool(delete_avatar, old_key)
        except OSError:
            pass
    return await me(user, session)


@router.get("/presence", response_model=PresenceResponse, summary="Статус текущего пользователя")
async def presence(user: Annotated[User, Depends(get_current_user)]) -> PresenceResponse:
    return PresenceResponse(online=is_online(user.last_seen_at))


@router.post("/presence", response_model=PresenceResponse, summary="Обновить присутствие")
async def heartbeat(
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> PresenceResponse:
    await update_presence(session, user.id)
    return PresenceResponse(online=True)
