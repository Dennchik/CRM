from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import (
    generate_refresh_token,
    hash_password,
    hash_refresh_token,
    verify_password,
)
from app.modules.audit import service as audit_service
from app.modules.deals import service as deals_service
from app.modules.identity_access.errors import (
    EmailAlreadyRegisteredError,
    InactiveUserError,
    InvalidCredentialsError,
    InvalidRefreshTokenError,
    MemberNotFoundError,
    OrganizationSlugTakenError,
)
from app.modules.identity_access.models import AuthSession, Membership, Organization, User
from app.modules.identity_access.permissions import ROLE_OWNER
from app.modules.identity_access.schemas import (
    MembershipResponse,
    OrganizationMemberResponse,
    ProfileUpdate,
    RegisterRequest,
)

# Проверка пароля против фиктивного хеша выравнивает время ответа
# при отсутствии пользователя и защищает от перебора email.
_DUMMY_PASSWORD_HASH = hash_password("crystal-dummy-password")

# Несколько вкладок обновляют одну метку; отсутствие сигналов означает выход из сети.
PRESENCE_TIMEOUT = timedelta(minutes=5)


def is_online(last_seen_at: datetime | None, now: datetime | None = None) -> bool:
    return last_seen_at is not None and last_seen_at > (now or datetime.now(UTC)) - PRESENCE_TIMEOUT


async def update_presence(session: AsyncSession, user_id: UUID) -> None:
    await session.execute(update(User).where(User.id == user_id).values(last_seen_at=func.now()))
    await session.commit()


async def register_organization(session: AsyncSession, data: RegisterRequest) -> tuple[User, str]:
    email_taken = await session.scalar(select(User.id).where(User.email == data.email))
    if email_taken is not None:
        raise EmailAlreadyRegisteredError()

    slug_taken = await session.scalar(
        select(Organization.id).where(Organization.slug == data.organization_slug)
    )
    if slug_taken is not None:
        raise OrganizationSlugTakenError()

    organization = Organization(name=data.organization_name, slug=data.organization_slug)
    user = User(
        email=data.email,
        password_hash=hash_password(data.password),
        full_name=data.full_name,
    )
    session.add_all([organization, user])
    await session.flush()

    session.add(Membership(tenant_id=organization.id, user_id=user.id, role_code=ROLE_OWNER))
    await deals_service.seed_default_pipeline(session, organization.id)
    await audit_service.record(
        session,
        "organization.registered",
        actor_id=user.id,
        tenant_id=organization.id,
        details={"slug": organization.slug},
    )
    refresh_token = await create_session(session, user)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        error_text = str(exc.orig)
        if "uq_users_email" in error_text:
            raise EmailAlreadyRegisteredError() from exc
        if "uq_organizations_slug" in error_text:
            raise OrganizationSlugTakenError() from exc
        raise

    return user, refresh_token


async def authenticate(session: AsyncSession, email: str, password: str) -> tuple[User, str]:
    user = await session.scalar(select(User).where(User.email == email))
    if user is None:
        verify_password(password, _DUMMY_PASSWORD_HASH)
        await audit_service.record(
            session, "auth.login_failure", details={"email": email, "reason": "unknown_email"}
        )
        await session.commit()
        raise InvalidCredentialsError()
    if not verify_password(password, user.password_hash):
        await audit_service.record(
            session, "auth.login_failure", actor_id=user.id, details={"reason": "wrong_password"}
        )
        await session.commit()
        raise InvalidCredentialsError()
    if not user.is_active:
        await audit_service.record(
            session, "auth.login_failure", actor_id=user.id, details={"reason": "inactive"}
        )
        await session.commit()
        raise InactiveUserError()

    await audit_service.record(session, "auth.login_success", actor_id=user.id)
    refresh_token = await create_session(session, user)
    await session.commit()
    return user, refresh_token


async def get_active_membership(
    session: AsyncSession, user_id: UUID, tenant_id: UUID
) -> Membership | None:
    statement = (
        select(Membership)
        .join(Organization, Organization.id == Membership.tenant_id)
        .where(
            Membership.user_id == user_id,
            Membership.tenant_id == tenant_id,
            Membership.is_active.is_(True),
            Organization.is_active.is_(True),
        )
    )
    return await session.scalar(statement)


async def list_memberships(session: AsyncSession, user_id: UUID) -> list[MembershipResponse]:
    rows = await session.execute(
        select(Membership, Organization.name)
        .join(Organization, Organization.id == Membership.tenant_id)
        .where(Membership.user_id == user_id)
        .order_by(Membership.created_at)
    )
    return [
        MembershipResponse(
            tenant_id=membership.tenant_id,
            role_code=membership.role_code,
            is_active=membership.is_active,
            organization_name=organization_name,
            job_title=membership.job_title,
            department=membership.department,
        )
        for membership, organization_name in rows.all()
    ]


async def update_profile(
    session: AsyncSession, user: User, membership: Membership, data: ProfileUpdate
) -> None:
    user.first_name = data.first_name
    user.last_name = data.last_name or None
    user.middle_name = data.middle_name or None
    user.full_name = " ".join(
        part for part in (data.first_name, data.last_name, data.middle_name) if part
    )
    user.gender = data.gender or None
    user.notification_language = data.notification_language or None
    membership.job_title = data.job_title or None
    membership.department = data.department or None
    await session.commit()


async def list_organization_members(
    session: AsyncSession, tenant_id: UUID
) -> list[OrganizationMemberResponse]:
    rows = await session.execute(
        select(User.id, User.full_name, Membership.role_code)
        .join(Membership, Membership.user_id == User.id)
        .where(
            Membership.tenant_id == tenant_id,
            Membership.is_active.is_(True),
            User.is_active.is_(True),
        )
        .order_by(User.full_name, User.id)
    )
    return [
        OrganizationMemberResponse(user_id=user_id, full_name=full_name, role_code=role_code)
        for user_id, full_name, role_code in rows.all()
    ]


async def ensure_active_member(session: AsyncSession, tenant_id: UUID, user_id: UUID) -> None:
    member = await session.scalar(
        select(Membership.user_id)
        .join(User, User.id == Membership.user_id)
        .where(
            Membership.tenant_id == tenant_id,
            Membership.user_id == user_id,
            Membership.is_active.is_(True),
            User.is_active.is_(True),
        )
    )
    if member is None:
        raise MemberNotFoundError()


async def get_member_avatar_key(
    session: AsyncSession, tenant_id: UUID, user_id: UUID
) -> str | None:
    await ensure_active_member(session, tenant_id, user_id)
    return await session.scalar(select(User.avatar_key).where(User.id == user_id))


async def create_session(session: AsyncSession, user: User) -> str:
    token = generate_refresh_token()
    session.add(
        AuthSession(
            user_id=user.id,
            token_hash=hash_refresh_token(token),
            family_id=uuid4(),
            expires_at=datetime.now(UTC) + timedelta(days=get_settings().refresh_token_expire_days),
        )
    )
    return token


async def _revoke_family(session: AsyncSession, family_id: UUID) -> None:
    await session.execute(
        update(AuthSession)
        .where(AuthSession.family_id == family_id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )


async def rotate_session(session: AsyncSession, refresh_token: str) -> tuple[User, str]:
    row = await session.scalar(
        select(AuthSession).where(AuthSession.token_hash == hash_refresh_token(refresh_token))
    )
    if row is None:
        raise InvalidRefreshTokenError()
    if row.revoked_at is not None:
        # Повторное использование отозванного токена означает компрометацию:
        # отзываем всю семью сессий этого входа.
        await _revoke_family(session, row.family_id)
        await audit_service.record(
            session,
            "auth.session_reuse",
            actor_id=row.user_id,
            details={"family_id": str(row.family_id)},
        )
        await session.commit()
        raise InvalidRefreshTokenError()
    if row.expires_at <= datetime.now(UTC):
        raise InvalidRefreshTokenError()

    user = await session.get(User, row.user_id)
    if user is None or not user.is_active:
        raise InvalidRefreshTokenError()

    row.revoked_at = datetime.now(UTC)
    new_token = generate_refresh_token()
    session.add(
        AuthSession(
            user_id=row.user_id,
            token_hash=hash_refresh_token(new_token),
            family_id=row.family_id,
            expires_at=datetime.now(UTC) + timedelta(days=get_settings().refresh_token_expire_days),
        )
    )
    await session.commit()
    return user, new_token


async def revoke_session(session: AsyncSession, refresh_token: str) -> None:
    row = await session.scalar(
        select(AuthSession).where(AuthSession.token_hash == hash_refresh_token(refresh_token))
    )
    if row is None or row.revoked_at is not None:
        return
    await _revoke_family(session, row.family_id)
    await audit_service.record(session, "auth.logout", actor_id=row.user_id)
    await session.commit()
