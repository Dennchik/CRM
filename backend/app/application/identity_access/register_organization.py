from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.security import hash_password
from app.modules.audit import service as audit_service
from app.modules.deals import service as deals_service
from app.modules.identity_access.errors import (
    EmailAlreadyRegisteredError,
    OrganizationSlugTakenError,
)
from app.modules.identity_access.schemas import RegisterRequest
from app.modules.identity_access.service import create_session
from app.modules.product_registry.service import provision_default_products
from app.modules.relationships.definitions import list_definitions
from app.modules.relationships.models import TenantRelationshipPolicy
from app.platform_core.authorization.permissions import ROLE_OWNER
from app.platform_core.database_registry.ports import SecretProvider
from app.platform_core.identity.models import Membership, Organization, User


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


async def seed_tenant_registration(
    session: AsyncSession,
    tenant_id: UUID,
    actor_id: UUID,
    *,
    schema_ready_product_codes: frozenset[str],
) -> None:
    """Create the tenant-owned defaults after the Core registration saga provisions its DB."""
    await provision_default_products(
        session,
        tenant_id,
        actor_id,
        schema_ready_product_codes=schema_ready_product_codes,
    )
    session.add_all(
        [
            TenantRelationshipPolicy(
                tenant_id=tenant_id,
                relation_code=definition.relation_code,
                is_enabled=True,
            )
            for definition in list_definitions()
            if definition.storage == "typed"
            and definition.owner_product in schema_ready_product_codes
        ]
    )
    if "crm" in schema_ready_product_codes:
        await deals_service.seed_default_pipeline(session, tenant_id)
    await audit_service.record(
        session,
        "organization.registered",
        actor_id=actor_id,
        tenant_id=tenant_id,
        details={"registration_workflow": "core_tenant_saga"},
    )
    await session.flush()


async def register_organization_core(
    session: AsyncSession,
    data: RegisterRequest,
    *,
    settings: Settings,
    secret_provider: SecretProvider,
) -> tuple[User, str]:
    """Start an idempotent Core -> Tenant registration saga.

    Organization remains inactive until the provision worker seeds Tenant DB and
    atomically completes the durable Core operation.
    """
    import hashlib
    import secrets
    from uuid import uuid4

    from app.platform_core.audit.service import identity_audit_recorder
    from app.platform_core.database_registry.models import (
        DatabaseCluster,
        TenantDatabasePlacement,
    )
    from app.platform_core.database_registry.operations import enqueue_operation
    from app.platform_core.database_registry.ports import DatabaseCredentials
    from app.platform_core.identity.service import create_session as create_core_session

    if not settings.core_database_url:
        raise RuntimeError("Core registration requires CRYSTAL_CORE_DATABASE_URL.")
    if not settings.tdm_default_cluster_code:
        raise RuntimeError("CRYSTAL_TDM_DEFAULT_CLUSTER_CODE is required for Core registration.")

    email_taken = await session.scalar(select(User.id).where(User.email == data.email))
    if email_taken is not None:
        raise EmailAlreadyRegisteredError()
    slug_taken = await session.scalar(
        select(Organization.id).where(Organization.slug == data.organization_slug)
    )
    if slug_taken is not None:
        raise OrganizationSlugTakenError()
    cluster = await session.scalar(
        select(DatabaseCluster).where(
            DatabaseCluster.code == settings.tdm_default_cluster_code,
            DatabaseCluster.is_active.is_(True),
        )
    )
    if cluster is None:
        raise RuntimeError("Configured default tenant database cluster is unavailable.")

    organization_id = uuid4()
    user_id = uuid4()
    role_suffix = organization_id.hex[:16]
    migration_ref = f"{settings.tdm_tenant_secret_prefix.rstrip('/')}/{organization_id}/migration"
    runtime_ref = f"{settings.tdm_tenant_secret_prefix.rstrip('/')}/{organization_id}/runtime"
    migration_credentials = DatabaseCredentials(
        username=f"crystal_m_{role_suffix}",
        password=secrets.token_urlsafe(36),
    )
    runtime_credentials = DatabaseCredentials(
        username=f"crystal_r_{role_suffix}",
        password=secrets.token_urlsafe(36),
    )
    db_suffix = hashlib.sha256(organization_id.bytes).hexdigest()[:12]
    database_name = f"crystal_{data.organization_slug[:35].replace('-', '_')}_{db_suffix}"

    cluster_id = cluster.id
    # Release the read transaction before network calls to Vault.
    await session.rollback()
    stored_refs: list[str] = []
    try:
        await secret_provider.store(migration_ref, migration_credentials)
        stored_refs.append(migration_ref)
        await secret_provider.store(runtime_ref, runtime_credentials)
        stored_refs.append(runtime_ref)

        organization = Organization(
            id=organization_id,
            name=data.organization_name,
            slug=data.organization_slug,
            is_active=False,
        )
        user = User(
            id=user_id,
            email=data.email,
            password_hash=hash_password(data.password),
            full_name=data.full_name,
        )
        session.add_all([organization, user])
        await session.flush()
        session.add_all(
            [
                Membership(
                    tenant_id=organization_id,
                    user_id=user_id,
                    role_code=ROLE_OWNER,
                    is_active=True,
                ),
                TenantDatabasePlacement(
                    tenant_id=organization_id,
                    cluster_id=cluster_id,
                    database_name=database_name,
                    secret_ref=runtime_ref,
                    migration_secret_ref=migration_ref,
                    status="provisioning",
                ),
            ]
        )
        await session.flush()
        placement = await session.scalar(
            select(TenantDatabasePlacement).where(
                TenantDatabasePlacement.tenant_id == organization_id
            )
        )
        if placement is None:
            raise RuntimeError("Tenant database placement was not persisted.")
        await enqueue_operation(
            session,
            idempotency_key=f"tenant-provision:{organization_id}",
            tenant_id=organization_id,
            placement_id=placement.id,
            operation_type="provision",
            payload={
                "registration": {
                    "owner_user_id": str(user_id),
                    "organization_id": str(organization_id),
                }
            },
            requested_by=user_id,
        )
        await identity_audit_recorder.record(
            session,
            "organization.registration_started",
            actor_id=user_id,
            tenant_id=organization_id,
            details={"slug": data.organization_slug, "placement_id": str(placement.id)},
        )
        refresh_token = await create_core_session(session, user)
        await session.commit()
        return user, refresh_token
    except IntegrityError as exc:
        await session.rollback()
        for secret_ref in reversed(stored_refs):
            try:
                await secret_provider.delete(secret_ref)
            except Exception:
                pass
        error_text = str(exc.orig)
        if "uq_users_email" in error_text:
            raise EmailAlreadyRegisteredError() from exc
        if "uq_organizations_slug" in error_text:
            raise OrganizationSlugTakenError() from exc
        raise
    except Exception:
        await session.rollback()
        for secret_ref in reversed(stored_refs):
            try:
                await secret_provider.delete(secret_ref)
            except Exception:
                pass
        raise
