from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import (
    get_tenant_db_session as get_db_session,
    require_core_permission as require_permission,
    require_core_product as require_product,
)
from app.core.schemas import ListQuery, ListResponse
from app.core.tenant import TenantContext
from app.modules.contacts import service as contacts_service
from app.modules.contacts.models import Contact, ContactCompanyLink
from app.modules.contacts.schemas import (
    CompanyContactLinkResponse,
    ContactCompanyLinkCreate,
    ContactCompanyLinkResponse,
    ContactCreate,
    ContactResponse,
    ContactUpdate,
)
from app.platform_core.authorization.permissions import (
    PERMISSION_CONTACT_DELETE,
    PERMISSION_CONTACT_MANAGE,
    PERMISSION_CONTACT_VIEW,
)

router = APIRouter(
    prefix="/contacts", tags=["Contacts"], dependencies=[Depends(require_product("crm"))]
)


def _contact_response(
    contact: Contact, links: list[tuple[ContactCompanyLink, str]]
) -> ContactResponse:
    response = ContactResponse.model_validate(contact)
    response.companies = [
        ContactCompanyLinkResponse(
            id=link.id, company_id=link.company_id, company_name=name, role=link.role
        )
        for link, name in links
    ]
    return response


@router.get(
    "",
    response_model=ListResponse[ContactResponse],
    summary="Список контактов текущей организации",
)
async def list_contacts(
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_CONTACT_VIEW))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    page: Annotated[ListQuery, Depends()],
    search: Annotated[str | None, Query(max_length=200)] = None,
    include_archived: Annotated[bool, Query()] = False,
) -> ListResponse[ContactResponse]:
    items, total = await contacts_service.list_contacts(
        session, context.tenant_id, page, search, include_archived
    )
    grouped = await contacts_service.list_links_for_contacts(
        session, context.tenant_id, [contact.id for contact in items]
    )
    return ListResponse(
        items=[_contact_response(contact, grouped.get(contact.id, [])) for contact in items],
        total=total,
        limit=page.limit,
        offset=page.offset,
    )


@router.get(
    "/by-company/{company_id}",
    response_model=list[CompanyContactLinkResponse],
    summary="Контактные лица компании",
)
async def list_company_contacts(
    company_id: UUID,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_CONTACT_VIEW))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> list[CompanyContactLinkResponse]:
    links = await contacts_service.list_links_for_company(session, context.tenant_id, company_id)
    return [
        CompanyContactLinkResponse(
            id=link.id, contact_id=link.contact_id, contact_name=full_name, role=link.role
        )
        for link, full_name in links
    ]


@router.post(
    "",
    response_model=ContactResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Создание контакта",
)
async def create_contact(
    data: ContactCreate,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_CONTACT_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> ContactResponse:
    contact = await contacts_service.create_contact(session, context, data)
    return ContactResponse.model_validate(contact)


@router.get(
    "/{contact_id}",
    response_model=ContactResponse,
    summary="Карточка контакта со связями компаний",
)
async def get_contact(
    contact_id: UUID,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_CONTACT_VIEW))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> ContactResponse:
    contact = await contacts_service.get_contact(session, context.tenant_id, contact_id)
    links = await contacts_service.list_links_for_contact(session, context.tenant_id, contact_id)
    return _contact_response(contact, links)


@router.patch(
    "/{contact_id}",
    response_model=ContactResponse,
    summary="Изменение контакта",
)
async def update_contact(
    contact_id: UUID,
    data: ContactUpdate,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_CONTACT_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> ContactResponse:
    contact = await contacts_service.update_contact(session, context, contact_id, data)
    links = await contacts_service.list_links_for_contact(session, context.tenant_id, contact_id)
    return _contact_response(contact, links)


@router.delete(
    "/{contact_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Удаление контакта",
)
async def delete_contact(
    contact_id: UUID,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_CONTACT_DELETE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> None:
    await contacts_service.delete_contact(session, context, contact_id)


@router.post(
    "/{contact_id}/archive", response_model=ContactResponse, summary="Архивирование контакта"
)
async def archive_contact(
    contact_id: UUID,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_CONTACT_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> ContactResponse:
    contact = await contacts_service.archive_contact(session, context, contact_id)
    links = await contacts_service.list_links_for_contact(session, context.tenant_id, contact_id)
    response = ContactResponse.model_validate(contact)
    response.companies = [
        ContactCompanyLinkResponse(
            id=link.id, company_id=link.company_id, company_name=name, role=link.role
        )
        for link, name in links
    ]
    return response


@router.post(
    "/{contact_id}/restore", response_model=ContactResponse, summary="Восстановление контакта"
)
async def restore_contact(
    contact_id: UUID,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_CONTACT_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> ContactResponse:
    contact = await contacts_service.restore_contact(session, context, contact_id)
    links = await contacts_service.list_links_for_contact(session, context.tenant_id, contact_id)
    response = ContactResponse.model_validate(contact)
    response.companies = [
        ContactCompanyLinkResponse(
            id=link.id, company_id=link.company_id, company_name=name, role=link.role
        )
        for link, name in links
    ]
    return response


@router.post(
    "/{contact_id}/companies",
    response_model=ContactCompanyLinkResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Связь контакта с компанией",
)
async def add_company_link(
    contact_id: UUID,
    data: ContactCompanyLinkCreate,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_CONTACT_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> ContactCompanyLinkResponse:
    link, company_name = await contacts_service.add_company_link(session, context, contact_id, data)
    return ContactCompanyLinkResponse(
        id=link.id, company_id=link.company_id, company_name=company_name, role=link.role
    )


@router.delete(
    "/{contact_id}/companies/{link_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Удаление связи контакта с компанией",
)
async def remove_company_link(
    contact_id: UUID,
    link_id: UUID,
    context: Annotated[TenantContext, Depends(require_permission(PERMISSION_CONTACT_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> None:
    await contacts_service.remove_company_link(session, context, contact_id, link_id)
