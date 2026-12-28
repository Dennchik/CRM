from uuid import UUID

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.entity_lifecycle import ensure_entity_active, set_entity_archive_state
from app.core.query import apply_list_options
from app.core.schemas import ListQuery
from app.core.tenant import TenantContext
from app.modules.activities.history import detach_target_history
from app.modules.audit import service as audit_service
from app.modules.companies import service as companies_service
from app.modules.companies.models import Company
from app.modules.contacts import service as contacts_service
from app.modules.contacts.models import Contact
from app.modules.leads.errors import LeadNotFoundError
from app.modules.leads.models import Lead
from app.modules.leads.schemas import LeadCreate, LeadUpdate
from app.modules.relationships.lifecycle import prepare_endpoint_deletion
from app.modules.relationships.schemas import EntityReference

LeadRow = tuple[Lead, str | None, str | None]


async def _validate_links(
    session: AsyncSession, tenant_id: UUID, company_id: UUID | None, contact_id: UUID | None
) -> None:
    if company_id is not None:
        company = await companies_service.get_company(session, tenant_id, company_id)
        ensure_entity_active(company, "company")
    if contact_id is not None:
        contact = await contacts_service.get_contact(session, tenant_id, contact_id)
        ensure_entity_active(contact, "contact")


def _row_statement(lead_id: UUID | None, tenant_id: UUID) -> Select[Lead, str, str]:
    statement = (
        select(Lead, Company.name, Contact.full_name)
        .outerjoin(Company, Company.id == Lead.company_id)
        .outerjoin(Contact, Contact.id == Lead.contact_id)
        .where(Lead.tenant_id == tenant_id)
    )
    if lead_id is not None:
        statement = statement.where(Lead.id == lead_id)
    return statement


async def create_lead(session: AsyncSession, context: TenantContext, data: LeadCreate) -> Lead:
    await _validate_links(session, context.tenant_id, data.company_id, data.contact_id)
    lead = Lead(tenant_id=context.tenant_id, **data.model_dump())
    session.add(lead)
    await audit_service.record(
        session,
        "lead.created",
        actor_id=context.user_id,
        tenant_id=context.tenant_id,
        details={"title": lead.title, "status": lead.status},
    )
    await session.commit()
    return lead


async def get_lead(session: AsyncSession, tenant_id: UUID, lead_id: UUID) -> LeadRow:
    row = (await session.execute(_row_statement(lead_id, tenant_id))).first()
    if row is None:
        raise LeadNotFoundError()
    return row[0], row[1], row[2]


async def list_leads(
    session: AsyncSession,
    tenant_id: UUID,
    query: ListQuery,
    search: str | None = None,
    status: str | None = None,
    include_archived: bool = False,
) -> tuple[list[LeadRow], int]:
    conditions = [Lead.tenant_id == tenant_id]
    if not include_archived:
        conditions.append(Lead.archived_at.is_(None))
    if search:
        conditions.append(Lead.title.ilike(f"%{search}%"))
    if status is not None:
        conditions.append(Lead.status == status)
    statement = apply_list_options(
        _row_statement(None, tenant_id).where(*conditions),
        Lead,
        query,
        allowed_sort={"title", "status", "created_at", "updated_at"},
        default_sort="created_at",
    )
    rows = (await session.execute(statement)).all()
    total = await session.scalar(select(func.count()).select_from(Lead).where(*conditions))
    return [(row[0], row[1], row[2]) for row in rows], total or 0


async def update_lead(
    session: AsyncSession, context: TenantContext, lead_id: UUID, data: LeadUpdate
) -> LeadRow:
    lead, _, _ = await get_lead(session, context.tenant_id, lead_id)
    ensure_entity_active(lead, "lead")
    changes = data.model_dump(exclude_unset=True)
    await _validate_links(
        session, context.tenant_id, changes.get("company_id"), changes.get("contact_id")
    )
    for field, value in changes.items():
        setattr(lead, field, value)
    await audit_service.record(
        session,
        "lead.updated",
        actor_id=context.user_id,
        tenant_id=context.tenant_id,
        details={"lead_id": str(lead.id), "fields": sorted(changes)},
    )
    await session.commit()
    # updated_at вычисляется БД: без refresh lazy-загрузка упала бы в async-сессии.
    await session.refresh(lead)
    return await get_lead(session, context.tenant_id, lead_id)


async def archive_lead(session: AsyncSession, context: TenantContext, lead_id: UUID) -> Lead:
    await lock_lead_for_lifecycle(session, context.tenant_id, lead_id)
    lead, _, _ = await get_lead(session, context.tenant_id, lead_id)
    await set_entity_archive_state(
        session, context, lead, entity_type="lead", display_name=lead.title, archived=True
    )
    await session.commit()
    await session.refresh(lead)
    return lead


async def restore_lead(session: AsyncSession, context: TenantContext, lead_id: UUID) -> Lead:
    await lock_lead_for_lifecycle(session, context.tenant_id, lead_id)
    lead, _, _ = await get_lead(session, context.tenant_id, lead_id)
    await set_entity_archive_state(
        session, context, lead, entity_type="lead", display_name=lead.title, archived=False
    )
    await session.commit()
    await session.refresh(lead)
    return lead


async def delete_lead(session: AsyncSession, context: TenantContext, lead_id: UUID) -> None:
    lead, _, _ = await get_lead(session, context.tenant_id, lead_id)
    await prepare_endpoint_deletion(
        session, context, EntityReference(product_code="crm", entity_type="lead", entity_id=lead.id)
    )
    await detach_target_history(session, context.tenant_id, "lead", lead.id, lead.title)
    await audit_service.record(
        session,
        "lead.deleted",
        actor_id=context.user_id,
        tenant_id=context.tenant_id,
        details={"lead_id": str(lead.id), "title": lead.title},
    )
    await session.delete(lead)
    await session.commit()


async def list_relationship_records_for_company(
    session: AsyncSession, tenant_id: UUID, company_id: UUID
) -> list[Lead]:
    """Публичная выборка лидов, связанных с указанной компанией."""
    return list(
        await session.scalars(
            select(Lead)
            .where(Lead.tenant_id == tenant_id, Lead.company_id == company_id)
            .order_by(Lead.created_at.desc(), Lead.id)
        )
    )


async def list_relationship_records_for_contact(
    session: AsyncSession, tenant_id: UUID, contact_id: UUID
) -> list[Lead]:
    """Публичная выборка лидов, связанных с указанным контактом."""
    return list(
        await session.scalars(
            select(Lead)
            .where(Lead.tenant_id == tenant_id, Lead.contact_id == contact_id)
            .order_by(Lead.created_at.desc(), Lead.id)
        )
    )


async def lock_lead_for_lifecycle(session: AsyncSession, tenant_id: UUID, lead_id: UUID) -> None:
    lead = await session.scalar(
        select(Lead).where(Lead.id == lead_id, Lead.tenant_id == tenant_id).with_for_update()
    )
    if lead is None:
        raise LeadNotFoundError()
