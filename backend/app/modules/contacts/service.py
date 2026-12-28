from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.entity_lifecycle import ensure_entity_active, set_entity_archive_state
from app.core.query import apply_list_options
from app.core.schemas import ListQuery
from app.core.tenant import TenantContext
from app.modules.activities.history import detach_target_history
from app.modules.audit import service as audit_service
from app.modules.companies import service as companies_service
from app.modules.companies.models import Company
from app.modules.contacts.errors import (
    ContactLinkExistsError,
    ContactLinkNotFoundError,
    ContactNotFoundError,
)
from app.modules.contacts.models import Contact, ContactCompanyLink
from app.modules.contacts.schemas import ContactCompanyLinkCreate, ContactCreate, ContactUpdate
from app.modules.relationships.lifecycle import prepare_endpoint_deletion
from app.modules.relationships.schemas import EntityReference


async def create_contact(
    session: AsyncSession, context: TenantContext, data: ContactCreate
) -> Contact:
    contact = Contact(tenant_id=context.tenant_id, **data.model_dump())
    session.add(contact)
    await audit_service.record(
        session,
        "contact.created",
        actor_id=context.user_id,
        tenant_id=context.tenant_id,
        details={"full_name": contact.full_name},
    )
    await session.commit()
    return contact


async def get_contact(session: AsyncSession, tenant_id: UUID, contact_id: UUID) -> Contact:
    contact = await session.scalar(
        select(Contact).where(Contact.id == contact_id, Contact.tenant_id == tenant_id)
    )
    if contact is None:
        raise ContactNotFoundError()
    return contact


async def list_contacts(
    session: AsyncSession,
    tenant_id: UUID,
    query: ListQuery,
    search: str | None = None,
    include_archived: bool = False,
) -> tuple[list[Contact], int]:
    conditions = [Contact.tenant_id == tenant_id]
    if not include_archived:
        conditions.append(Contact.archived_at.is_(None))
    if search:
        conditions.append(Contact.full_name.ilike(f"%{search}%"))
    statement = apply_list_options(
        select(Contact).where(*conditions),
        Contact,
        query,
        allowed_sort={"full_name", "created_at", "updated_at"},
        default_sort="created_at",
    )
    items = list(await session.scalars(statement))
    total = await session.scalar(select(func.count()).select_from(Contact).where(*conditions))
    return items, total or 0


async def update_contact(
    session: AsyncSession, context: TenantContext, contact_id: UUID, data: ContactUpdate
) -> Contact:
    contact = await get_contact(session, context.tenant_id, contact_id)
    ensure_entity_active(contact, "contact")
    changes = data.model_dump(exclude_unset=True)
    for field, value in changes.items():
        setattr(contact, field, value)
    await audit_service.record(
        session,
        "contact.updated",
        actor_id=context.user_id,
        tenant_id=context.tenant_id,
        details={"contact_id": str(contact.id), "fields": sorted(changes)},
    )
    await session.commit()
    # updated_at вычисляется БД: без refresh lazy-загрузка упала бы в async-сессии.
    await session.refresh(contact)
    return contact


async def archive_contact(
    session: AsyncSession, context: TenantContext, contact_id: UUID
) -> Contact:
    await lock_contact_for_lifecycle(session, context.tenant_id, contact_id)
    contact = await get_contact(session, context.tenant_id, contact_id)
    await set_entity_archive_state(
        session,
        context,
        contact,
        entity_type="contact",
        display_name=contact.full_name,
        archived=True,
    )
    await session.commit()
    await session.refresh(contact)
    return contact


async def restore_contact(
    session: AsyncSession, context: TenantContext, contact_id: UUID
) -> Contact:
    await lock_contact_for_lifecycle(session, context.tenant_id, contact_id)
    contact = await get_contact(session, context.tenant_id, contact_id)
    await set_entity_archive_state(
        session,
        context,
        contact,
        entity_type="contact",
        display_name=contact.full_name,
        archived=False,
    )
    await session.commit()
    await session.refresh(contact)
    return contact


async def delete_contact(session: AsyncSession, context: TenantContext, contact_id: UUID) -> None:
    contact = await get_contact(session, context.tenant_id, contact_id)
    await prepare_endpoint_deletion(
        session,
        context,
        EntityReference(product_code="crm", entity_type="contact", entity_id=contact.id),
    )
    await detach_target_history(
        session, context.tenant_id, "contact", contact.id, contact.full_name
    )
    await audit_service.record(
        session,
        "contact.deleted",
        actor_id=context.user_id,
        tenant_id=context.tenant_id,
        details={"contact_id": str(contact.id), "full_name": contact.full_name},
    )
    await session.delete(contact)
    await session.commit()


async def list_links_for_contact(
    session: AsyncSession, tenant_id: UUID, contact_id: UUID
) -> list[tuple[ContactCompanyLink, str]]:
    rows = await session.execute(
        select(ContactCompanyLink, Company.name)
        .join(Company, Company.id == ContactCompanyLink.company_id)
        .where(
            ContactCompanyLink.tenant_id == tenant_id,
            ContactCompanyLink.contact_id == contact_id,
        )
        .order_by(Company.name)
    )
    return [(link, name) for link, name in rows.all()]


async def list_links_for_contacts(
    session: AsyncSession, tenant_id: UUID, contact_ids: list[UUID]
) -> dict[UUID, list[tuple[ContactCompanyLink, str]]]:
    if not contact_ids:
        return {}
    rows = await session.execute(
        select(ContactCompanyLink, Company.name)
        .join(Company, Company.id == ContactCompanyLink.company_id)
        .where(
            ContactCompanyLink.tenant_id == tenant_id,
            ContactCompanyLink.contact_id.in_(contact_ids),
        )
        .order_by(Company.name)
    )
    grouped: dict[UUID, list[tuple[ContactCompanyLink, str]]] = {}
    for link, name in rows.all():
        grouped.setdefault(link.contact_id, []).append((link, name))
    return grouped


async def list_links_for_company(
    session: AsyncSession, tenant_id: UUID, company_id: UUID
) -> list[tuple[ContactCompanyLink, str]]:
    rows = await session.execute(
        select(ContactCompanyLink, Contact.full_name)
        .join(Contact, Contact.id == ContactCompanyLink.contact_id)
        .where(
            ContactCompanyLink.tenant_id == tenant_id,
            ContactCompanyLink.company_id == company_id,
        )
        .order_by(Contact.full_name)
    )
    return [(link, full_name) for link, full_name in rows.all()]


async def add_company_link(
    session: AsyncSession,
    context: TenantContext,
    contact_id: UUID,
    data: ContactCompanyLinkCreate,
) -> tuple[ContactCompanyLink, str]:
    contact = await get_contact(session, context.tenant_id, contact_id)
    ensure_entity_active(contact, "contact")
    company = await companies_service.get_company(session, context.tenant_id, data.company_id)
    ensure_entity_active(company, "company")
    existing = await session.scalar(
        select(ContactCompanyLink.id).where(
            ContactCompanyLink.tenant_id == context.tenant_id,
            ContactCompanyLink.contact_id == contact_id,
            ContactCompanyLink.company_id == data.company_id,
        )
    )
    if existing is not None:
        raise ContactLinkExistsError()
    link = ContactCompanyLink(
        tenant_id=context.tenant_id,
        contact_id=contact_id,
        company_id=data.company_id,
        role=data.role,
    )
    session.add(link)
    await audit_service.record(
        session,
        "contact.link_added",
        actor_id=context.user_id,
        tenant_id=context.tenant_id,
        details={"contact_id": str(contact_id), "company_id": str(data.company_id)},
    )
    await session.commit()
    return link, company.name


async def remove_company_link(
    session: AsyncSession, context: TenantContext, contact_id: UUID, link_id: UUID
) -> None:
    link = await session.scalar(
        select(ContactCompanyLink).where(
            ContactCompanyLink.id == link_id,
            ContactCompanyLink.tenant_id == context.tenant_id,
            ContactCompanyLink.contact_id == contact_id,
        )
    )
    if link is None:
        raise ContactLinkNotFoundError()
    await audit_service.record(
        session,
        "contact.link_removed",
        actor_id=context.user_id,
        tenant_id=context.tenant_id,
        details={"contact_id": str(contact_id), "company_id": str(link.company_id)},
    )
    await session.delete(link)
    await session.commit()


async def list_company_relationship_records_for_contact(
    session: AsyncSession, tenant_id: UUID, contact_id: UUID
) -> list[ContactCompanyLink]:
    """Публичная выборка связей ContactCompanyLink для карточки контакта."""
    return list(
        await session.scalars(
            select(ContactCompanyLink)
            .where(
                ContactCompanyLink.tenant_id == tenant_id,
                ContactCompanyLink.contact_id == contact_id,
            )
            .order_by(ContactCompanyLink.created_at.desc(), ContactCompanyLink.id)
        )
    )


async def list_contact_relationship_records_for_company(
    session: AsyncSession, tenant_id: UUID, company_id: UUID
) -> list[ContactCompanyLink]:
    """Публичная выборка связей ContactCompanyLink для карточки компании."""
    return list(
        await session.scalars(
            select(ContactCompanyLink)
            .where(
                ContactCompanyLink.tenant_id == tenant_id,
                ContactCompanyLink.company_id == company_id,
            )
            .order_by(ContactCompanyLink.created_at.desc(), ContactCompanyLink.id)
        )
    )


async def lock_contact_for_lifecycle(
    session: AsyncSession, tenant_id: UUID, contact_id: UUID
) -> None:
    contact = await session.scalar(
        select(Contact)
        .where(Contact.id == contact_id, Contact.tenant_id == tenant_id)
        .with_for_update()
    )
    if contact is None:
        raise ContactNotFoundError()
