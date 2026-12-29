from __future__ import annotations

import hashlib
import secrets
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.modules.identity_access.schemas import CreateOrganizationRequest
from app.platform_core.audit.service import identity_audit_recorder
from app.platform_core.authorization.permissions import ROLE_OWNER
from app.platform_core.database_registry.models import DatabaseCluster, TenantDatabasePlacement
from app.platform_core.database_registry.ports import DatabaseCredentials, SecretProvider
from app.platform_core.events.schemas import ProvisionRequested
from app.platform_core.events.service import publish_core_event
from app.platform_core.identity.errors import (
    InactiveUserError,
    OrganizationSlugTakenError,
)
from app.platform_core.identity.models import Membership, Organization, User


async def create_organization_for_existing_user(
    session: AsyncSession,
    user_id: UUID,
    data: CreateOrganizationRequest,
    *,
    settings: Settings,
    secret_provider: SecretProvider,
) -> Organization:
    """Start an independent Core -> Tenant provisioning saga for an existing global User."""
    if not settings.core_database_url:
        raise RuntimeError("Creating an additional organization requires Platform Core database.")
    if not settings.tdm_default_cluster_code:
        raise RuntimeError("CRYSTAL_TDM_DEFAULT_CLUSTER_CODE is required.")

    user = await session.scalar(
        select(User).where(User.id == user_id, User.is_active.is_(True)).with_for_update()
    )
    if user is None:
        raise InactiveUserError()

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
    role_suffix = organization_id.hex[:16]
    secret_prefix = settings.tdm_tenant_secret_prefix.rstrip("/")
    migration_ref = f"{secret_prefix}/{organization_id}/migration"
    runtime_ref = f"{secret_prefix}/{organization_id}/runtime"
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

    # Release the Core transaction before network calls to the secret provider.
    await session.rollback()
    stored_refs: list[str] = []
    try:
        await secret_provider.store(migration_ref, migration_credentials)
        stored_refs.append(migration_ref)
        await secret_provider.store(runtime_ref, runtime_credentials)
        stored_refs.append(runtime_ref)

        current_user = await session.scalar(
            select(User).where(User.id == user_id, User.is_active.is_(True)).with_for_update()
        )
        if current_user is None:
            raise InactiveUserError()

        organization = Organization(
            id=organization_id,
            name=data.organization_name,
            slug=data.organization_slug,
            is_active=False,
        )
        session.add(organization)
        await session.flush()
        placement = TenantDatabasePlacement(
            tenant_id=organization_id,
            cluster_id=cluster_id,
            database_name=database_name,
            secret_ref=runtime_ref,
            migration_secret_ref=migration_ref,
            status="provisioning",
        )
        session.add_all(
            [
                Membership(
                    tenant_id=organization_id,
                    user_id=user_id,
                    role_code=ROLE_OWNER,
                    is_active=True,
                ),
                placement,
            ]
        )
        await session.flush()
        await publish_core_event(
            session,
            ProvisionRequested(
                tenant_id=organization_id,
                placement_id=placement.id,
                owner_user_id=user_id,
            ),
            event_key=f"tenant-provision-requested:{organization_id}",
            producer="platform.identity",
        )
        await identity_audit_recorder.record(
            session,
            "organization.creation_started",
            actor_id=user_id,
            tenant_id=organization_id,
            details={"slug": data.organization_slug, "placement_id": str(placement.id)},
        )
        await session.commit()
        return organization
    except IntegrityError as exc:
        await session.rollback()
        for secret_ref in reversed(stored_refs):
            try:
                await secret_provider.delete(secret_ref)
            except Exception:
                pass
        error_text = str(exc.orig)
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
