from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.modules.audit import service as audit_service
from app.modules.deals import service as deals_service
from app.modules.identity_access.errors import (
    EmailAlreadyRegisteredError,
    OrganizationSlugTakenError,
)
from app.modules.identity_access.models import Membership, Organization, User
from app.modules.identity_access.schemas import RegisterRequest
from app.modules.identity_access.service import create_session
from app.modules.product_registry.service import provision_default_products
from app.modules.relationships.definitions import list_definitions
from app.modules.relationships.models import TenantRelationshipPolicy
from app.platform_core.authorization.permissions import ROLE_OWNER


async def register_organization(session: AsyncSession, data: RegisterRequest) -> tuple[User, str]:
    """Оркестрация регистрации организации и начальных данных в одной транзакции."""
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
    await provision_default_products(session, organization.id, user.id)
    session.add_all(
        [
            TenantRelationshipPolicy(
                tenant_id=organization.id,
                relation_code=definition.relation_code,
                is_enabled=True,
            )
            for definition in list_definitions()
            if definition.storage == "typed"
        ]
    )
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
