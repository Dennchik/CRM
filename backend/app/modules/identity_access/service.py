from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password, verify_password
from app.modules.audit import service as audit_service
from app.modules.identity_access.errors import (
    EmailAlreadyRegisteredError,
    InactiveUserError,
    InvalidCredentialsError,
    OrganizationSlugTakenError,
)
from app.modules.identity_access.models import Membership, Organization, User
from app.modules.identity_access.permissions import ROLE_OWNER
from app.modules.identity_access.schemas import MembershipResponse, RegisterRequest

# Проверка пароля против фиктивного хеша выравнивает время ответа
# при отсутствии пользователя и защищает от перебора email.
_DUMMY_PASSWORD_HASH = hash_password("crystal-dummy-password")


async def register_organization(session: AsyncSession, data: RegisterRequest) -> User:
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
    await audit_service.record(
        session,
        "organization.registered",
        actor_id=user.id,
        tenant_id=organization.id,
        details={"slug": organization.slug},
    )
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

    return user


async def authenticate(session: AsyncSession, email: str, password: str) -> User:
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
    await session.commit()
    return user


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
        )
        for membership, organization_name in rows.all()
    ]
