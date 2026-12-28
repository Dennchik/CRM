from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.entity_lifecycle import ensure_entity_active, set_entity_archive_state
from app.core.query import apply_list_options
from app.core.schemas import ListQuery
from app.core.tenant import TenantContext
from app.modules.activities.history import detach_target_history
from app.modules.audit import service as audit_service
from app.modules.companies.errors import CompanyNotFoundError
from app.modules.companies.models import Company
from app.modules.companies.schemas import CompanyCreate, CompanyUpdate
from app.modules.relationships.lifecycle import prepare_endpoint_deletion
from app.modules.relationships.schemas import EntityReference


async def create_company(
    session: AsyncSession, context: TenantContext, data: CompanyCreate
) -> Company:
    company = Company(tenant_id=context.tenant_id, **data.model_dump())
    session.add(company)
    await audit_service.record(
        session,
        "company.created",
        actor_id=context.user_id,
        tenant_id=context.tenant_id,
        details={"name": company.name},
    )
    await session.commit()
    return company


async def get_company(session: AsyncSession, tenant_id: UUID, company_id: UUID) -> Company:
    company = await session.scalar(
        select(Company).where(Company.id == company_id, Company.tenant_id == tenant_id)
    )
    if company is None:
        raise CompanyNotFoundError()
    return company


async def list_companies(
    session: AsyncSession,
    tenant_id: UUID,
    query: ListQuery,
    search: str | None = None,
    include_archived: bool = False,
) -> tuple[list[Company], int]:
    conditions = [Company.tenant_id == tenant_id]
    if not include_archived:
        conditions.append(Company.archived_at.is_(None))
    if search:
        conditions.append(Company.name.ilike(f"%{search}%"))
    statement = apply_list_options(
        select(Company).where(*conditions),
        Company,
        query,
        allowed_sort={"name", "created_at", "updated_at"},
        default_sort="created_at",
    )
    items = list(await session.scalars(statement))
    total = await session.scalar(select(func.count()).select_from(Company).where(*conditions))
    return items, total or 0


async def update_company(
    session: AsyncSession, context: TenantContext, company_id: UUID, data: CompanyUpdate
) -> Company:
    company = await get_company(session, context.tenant_id, company_id)
    ensure_entity_active(company, "company")
    changes = data.model_dump(exclude_unset=True)
    for field, value in changes.items():
        setattr(company, field, value)
    await audit_service.record(
        session,
        "company.updated",
        actor_id=context.user_id,
        tenant_id=context.tenant_id,
        details={"company_id": str(company.id), "fields": sorted(changes)},
    )
    await session.commit()
    # updated_at вычисляется БД: без refresh lazy-загрузка упала бы в async-сессии.
    await session.refresh(company)
    return company


async def archive_company(
    session: AsyncSession, context: TenantContext, company_id: UUID
) -> Company:
    await lock_company_for_lifecycle(session, context.tenant_id, company_id)
    company = await get_company(session, context.tenant_id, company_id)
    await set_entity_archive_state(
        session, context, company, entity_type="company", display_name=company.name, archived=True
    )
    await session.commit()
    await session.refresh(company)
    return company


async def restore_company(
    session: AsyncSession, context: TenantContext, company_id: UUID
) -> Company:
    await lock_company_for_lifecycle(session, context.tenant_id, company_id)
    company = await get_company(session, context.tenant_id, company_id)
    await set_entity_archive_state(
        session, context, company, entity_type="company", display_name=company.name, archived=False
    )
    await session.commit()
    await session.refresh(company)
    return company


async def delete_company(session: AsyncSession, context: TenantContext, company_id: UUID) -> None:
    company = await get_company(session, context.tenant_id, company_id)
    await prepare_endpoint_deletion(
        session,
        context,
        EntityReference(product_code="crm", entity_type="company", entity_id=company.id),
    )
    await detach_target_history(session, context.tenant_id, "company", company.id, company.name)
    await audit_service.record(
        session,
        "company.deleted",
        actor_id=context.user_id,
        tenant_id=context.tenant_id,
        details={"company_id": str(company.id), "name": company.name},
    )
    await session.delete(company)
    await session.commit()


async def lock_company_for_lifecycle(
    session: AsyncSession, tenant_id: UUID, company_id: UUID
) -> None:
    company = await session.scalar(
        select(Company)
        .where(Company.id == company_id, Company.tenant_id == tenant_id)
        .with_for_update()
    )
    if company is None:
        raise CompanyNotFoundError()
