from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol, cast
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.companies import service as companies_service
from app.modules.companies.errors import CompanyNotFoundError
from app.modules.contacts import service as contacts_service
from app.modules.contacts.errors import ContactNotFoundError
from app.modules.deals import service as deals_service
from app.modules.deals.errors import DealNotFoundError
from app.modules.leads import service as leads_service
from app.modules.leads.errors import LeadNotFoundError
from app.modules.relationships.schemas import EntityPreview, EntityReference
from app.modules.tasks import service as tasks_service
from app.modules.tasks.errors import TaskNotFoundError
from app.platform_core.authorization.permissions import (
    PERMISSION_COMPANY_MANAGE,
    PERMISSION_COMPANY_VIEW,
    PERMISSION_CONTACT_MANAGE,
    PERMISSION_CONTACT_VIEW,
    PERMISSION_DEAL_MANAGE,
    PERMISSION_DEAL_VIEW,
    PERMISSION_LEAD_MANAGE,
    PERMISSION_LEAD_VIEW,
    PERMISSION_TASK_MANAGE,
    PERMISSION_TASK_VIEW,
    has_permission,
)


@dataclass(frozen=True, slots=True)
class TypedRelationshipRecord:
    relation_code: str
    source: EntityReference
    target: EntityReference
    created_at: datetime
    created_by: UUID | None = None
    metadata: dict[str, object] | None = None


class EntityProvider(Protocol):
    product_code: str
    entity_type: str

    async def get_preview(
        self, session: AsyncSession, tenant_id: UUID, reference: EntityReference
    ) -> EntityPreview: ...

    async def lock(
        self, session: AsyncSession, tenant_id: UUID, reference: EntityReference
    ) -> None: ...

    async def list_typed_relationships(
        self,
        session: AsyncSession,
        tenant_id: UUID,
        reference: EntityReference,
        direction: str,
    ) -> list[TypedRelationshipRecord]: ...

    def can_view(self, role_code: str) -> bool: ...

    def can_manage(self, role_code: str) -> bool: ...


def _reference(product_code: str, entity_type: str, entity_id: UUID) -> EntityReference:
    return EntityReference(
        product_code=product_code,
        entity_type=entity_type,
        entity_id=entity_id,
    )


def _record(
    relation_code: str,
    source: EntityReference,
    target: EntityReference,
    created_at: datetime,
    *,
    created_by: UUID | None = None,
    metadata: dict[str, object] | None = None,
) -> TypedRelationshipRecord:
    return TypedRelationshipRecord(
        relation_code=relation_code,
        source=source,
        target=target,
        created_at=created_at,
        created_by=created_by,
        metadata=metadata or {},
    )


def _allows(direction: str, relation_direction: str) -> bool:
    return direction == "both" or direction == relation_direction


def _not_found() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail={"code": "relationship_endpoint_not_found", "message": "Объект не найден."},
    )


class TaskProvider:
    product_code = "tasks"
    entity_type = "task"

    async def lock(
        self, session: AsyncSession, tenant_id: UUID, reference: EntityReference
    ) -> None:
        try:
            await tasks_service.lock_task_for_lifecycle(session, tenant_id, reference.entity_id)
        except TaskNotFoundError as exc:
            raise _not_found() from exc

    async def get_preview(
        self, session: AsyncSession, tenant_id: UUID, reference: EntityReference
    ) -> EntityPreview:
        try:
            row = await tasks_service.get_task(session, tenant_id, reference.entity_id)
        except TaskNotFoundError as exc:
            raise _not_found() from exc
        task = row[0]
        return EntityPreview(
            product_code=self.product_code,
            entity_type=self.entity_type,
            entity_id=task.id,
            display_name=task.title,
            route_key="tasks.task.detail",
            lifecycle_state="archived" if task.archived_at is not None else "active",
        )

    def can_view(self, role_code: str) -> bool:
        return has_permission(role_code, PERMISSION_TASK_VIEW)

    def can_manage(self, role_code: str) -> bool:
        return has_permission(role_code, PERMISSION_TASK_MANAGE)

    async def list_typed_relationships(
        self,
        session: AsyncSession,
        tenant_id: UUID,
        reference: EntityReference,
        direction: str,
    ) -> list[TypedRelationshipRecord]:
        try:
            row = await tasks_service.get_task(session, tenant_id, reference.entity_id)
        except TaskNotFoundError as exc:
            raise _not_found() from exc
        task = row[0]
        result: list[TypedRelationshipRecord] = []
        task_ref = _reference("tasks", "task", task.id)
        if task.deal_id is not None and _allows(direction, "incoming"):
            result.append(
                _record(
                    "tasks.task_deal_context",
                    _reference("crm", "deal", task.deal_id),
                    task_ref,
                    task.created_at,
                    created_by=task.creator_id,
                )
            )
        for field, entity_type, code in (
            ("company_id", "company", "tasks.task_company"),
            ("contact_id", "contact", "tasks.task_contact"),
            ("lead_id", "lead", "tasks.task_lead"),
        ):
            entity_id = getattr(task, field)
            if entity_id is not None and _allows(direction, "outgoing"):
                result.append(
                    _record(
                        code,
                        task_ref,
                        _reference("crm", entity_type, entity_id),
                        task.created_at,
                        created_by=task.creator_id,
                    )
                )
        return result


class DealProvider:
    product_code = "crm"
    entity_type = "deal"

    async def lock(
        self, session: AsyncSession, tenant_id: UUID, reference: EntityReference
    ) -> None:
        try:
            await deals_service.lock_deal_for_lifecycle(session, tenant_id, reference.entity_id)
        except DealNotFoundError as exc:
            raise _not_found() from exc

    async def get_preview(
        self, session: AsyncSession, tenant_id: UUID, reference: EntityReference
    ) -> EntityPreview:
        try:
            row = await deals_service.get_deal(session, tenant_id, reference.entity_id)
        except DealNotFoundError as exc:
            raise _not_found() from exc
        deal = row[0]
        return EntityPreview(
            product_code=self.product_code,
            entity_type=self.entity_type,
            entity_id=deal.id,
            display_name=deal.title,
            route_key="crm.deal.detail",
            lifecycle_state="archived" if deal.archived_at is not None else "active",
        )

    def can_view(self, role_code: str) -> bool:
        return has_permission(role_code, PERMISSION_DEAL_VIEW)

    def can_manage(self, role_code: str) -> bool:
        return has_permission(role_code, PERMISSION_DEAL_MANAGE)

    async def list_typed_relationships(
        self,
        session: AsyncSession,
        tenant_id: UUID,
        reference: EntityReference,
        direction: str,
    ) -> list[TypedRelationshipRecord]:
        try:
            row = await deals_service.get_deal(session, tenant_id, reference.entity_id)
        except DealNotFoundError as exc:
            raise _not_found() from exc
        deal = row[0]
        result: list[TypedRelationshipRecord] = []
        deal_ref = _reference("crm", "deal", deal.id)
        for field, entity_type, code in (
            ("company_id", "company", "crm.deal_company"),
            ("contact_id", "contact", "crm.deal_contact"),
            ("lead_id", "lead", "crm.deal_lead"),
        ):
            entity_id = getattr(deal, field)
            if entity_id is not None and _allows(direction, "outgoing"):
                result.append(
                    _record(
                        code,
                        deal_ref,
                        _reference("crm", entity_type, entity_id),
                        deal.created_at,
                    )
                )
        if _allows(direction, "incoming"):
            tasks = await tasks_service.list_relationship_records_for_deal(
                session, tenant_id, deal.id
            )
            for task in tasks:
                result.append(
                    _record(
                        "tasks.task_deal_context",
                        deal_ref,
                        _reference("tasks", "task", task.id),
                        task.created_at,
                        created_by=task.creator_id,
                    )
                )
        return result


class CompanyProvider:
    product_code = "crm"
    entity_type = "company"

    async def lock(
        self, session: AsyncSession, tenant_id: UUID, reference: EntityReference
    ) -> None:
        try:
            await companies_service.lock_company_for_lifecycle(
                session, tenant_id, reference.entity_id
            )
        except CompanyNotFoundError as exc:
            raise _not_found() from exc

    async def get_preview(
        self, session: AsyncSession, tenant_id: UUID, reference: EntityReference
    ) -> EntityPreview:
        try:
            company = await companies_service.get_company(session, tenant_id, reference.entity_id)
        except CompanyNotFoundError as exc:
            raise _not_found() from exc
        return EntityPreview(
            product_code=self.product_code,
            entity_type=self.entity_type,
            entity_id=company.id,
            display_name=company.name,
            route_key="crm.company.detail",
            lifecycle_state="archived" if company.archived_at is not None else "active",
        )

    def can_view(self, role_code: str) -> bool:
        return has_permission(role_code, PERMISSION_COMPANY_VIEW)

    def can_manage(self, role_code: str) -> bool:
        return has_permission(role_code, PERMISSION_COMPANY_MANAGE)

    async def list_typed_relationships(
        self,
        session: AsyncSession,
        tenant_id: UUID,
        reference: EntityReference,
        direction: str,
    ) -> list[TypedRelationshipRecord]:
        try:
            company = await companies_service.get_company(session, tenant_id, reference.entity_id)
        except CompanyNotFoundError as exc:
            raise _not_found() from exc
        result: list[TypedRelationshipRecord] = []
        company_ref = _reference("crm", "company", company.id)
        if _allows(direction, "incoming"):
            for deal in await deals_service.list_relationship_records_for_company(
                session, tenant_id, company.id
            ):
                result.append(
                    _record(
                        "crm.deal_company",
                        _reference("crm", "deal", deal.id),
                        company_ref,
                        deal.created_at,
                    )
                )
            for task in await tasks_service.list_relationship_records_for_company(
                session, tenant_id, company.id
            ):
                result.append(
                    _record(
                        "tasks.task_company",
                        _reference("tasks", "task", task.id),
                        company_ref,
                        task.created_at,
                        created_by=task.creator_id,
                    )
                )
            for lead in await leads_service.list_relationship_records_for_company(
                session, tenant_id, company.id
            ):
                result.append(
                    _record(
                        "crm.lead_company",
                        _reference("crm", "lead", lead.id),
                        company_ref,
                        lead.created_at,
                    )
                )
            for link in await contacts_service.list_contact_relationship_records_for_company(
                session, tenant_id, company.id
            ):
                result.append(
                    _record(
                        "crm.contact_company",
                        _reference("crm", "contact", link.contact_id),
                        company_ref,
                        link.created_at,
                        metadata={"role": link.role} if link.role else {},
                    )
                )
        return result


class ContactProvider:
    product_code = "crm"
    entity_type = "contact"

    async def lock(
        self, session: AsyncSession, tenant_id: UUID, reference: EntityReference
    ) -> None:
        try:
            await contacts_service.lock_contact_for_lifecycle(
                session, tenant_id, reference.entity_id
            )
        except ContactNotFoundError as exc:
            raise _not_found() from exc

    async def get_preview(
        self, session: AsyncSession, tenant_id: UUID, reference: EntityReference
    ) -> EntityPreview:
        try:
            contact = await contacts_service.get_contact(session, tenant_id, reference.entity_id)
        except ContactNotFoundError as exc:
            raise _not_found() from exc
        return EntityPreview(
            product_code=self.product_code,
            entity_type=self.entity_type,
            entity_id=contact.id,
            display_name=contact.full_name,
            route_key="crm.contact.detail",
            lifecycle_state="archived" if contact.archived_at is not None else "active",
        )

    def can_view(self, role_code: str) -> bool:
        return has_permission(role_code, PERMISSION_CONTACT_VIEW)

    def can_manage(self, role_code: str) -> bool:
        return has_permission(role_code, PERMISSION_CONTACT_MANAGE)

    async def list_typed_relationships(
        self,
        session: AsyncSession,
        tenant_id: UUID,
        reference: EntityReference,
        direction: str,
    ) -> list[TypedRelationshipRecord]:
        try:
            contact = await contacts_service.get_contact(session, tenant_id, reference.entity_id)
        except ContactNotFoundError as exc:
            raise _not_found() from exc
        result: list[TypedRelationshipRecord] = []
        contact_ref = _reference("crm", "contact", contact.id)
        if _allows(direction, "incoming"):
            for deal in await deals_service.list_relationship_records_for_contact(
                session, tenant_id, contact.id
            ):
                result.append(
                    _record(
                        "crm.deal_contact",
                        _reference("crm", "deal", deal.id),
                        contact_ref,
                        deal.created_at,
                    )
                )
            for task in await tasks_service.list_relationship_records_for_contact(
                session, tenant_id, contact.id
            ):
                result.append(
                    _record(
                        "tasks.task_contact",
                        _reference("tasks", "task", task.id),
                        contact_ref,
                        task.created_at,
                        created_by=task.creator_id,
                    )
                )
            for lead in await leads_service.list_relationship_records_for_contact(
                session, tenant_id, contact.id
            ):
                result.append(
                    _record(
                        "crm.lead_contact",
                        _reference("crm", "lead", lead.id),
                        contact_ref,
                        lead.created_at,
                    )
                )
        if _allows(direction, "outgoing"):
            for link in await contacts_service.list_company_relationship_records_for_contact(
                session, tenant_id, contact.id
            ):
                result.append(
                    _record(
                        "crm.contact_company",
                        contact_ref,
                        _reference("crm", "company", link.company_id),
                        link.created_at,
                        metadata={"role": link.role} if link.role else {},
                    )
                )
        return result


class LeadProvider:
    product_code = "crm"
    entity_type = "lead"

    async def lock(
        self, session: AsyncSession, tenant_id: UUID, reference: EntityReference
    ) -> None:
        try:
            await leads_service.lock_lead_for_lifecycle(session, tenant_id, reference.entity_id)
        except LeadNotFoundError as exc:
            raise _not_found() from exc

    async def get_preview(
        self, session: AsyncSession, tenant_id: UUID, reference: EntityReference
    ) -> EntityPreview:
        try:
            row = await leads_service.get_lead(session, tenant_id, reference.entity_id)
        except LeadNotFoundError as exc:
            raise _not_found() from exc
        lead = row[0]
        return EntityPreview(
            product_code=self.product_code,
            entity_type=self.entity_type,
            entity_id=lead.id,
            display_name=lead.title,
            route_key="crm.lead.detail",
            lifecycle_state="archived" if lead.archived_at is not None else "active",
        )

    def can_view(self, role_code: str) -> bool:
        return has_permission(role_code, PERMISSION_LEAD_VIEW)

    def can_manage(self, role_code: str) -> bool:
        return has_permission(role_code, PERMISSION_LEAD_MANAGE)

    async def list_typed_relationships(
        self,
        session: AsyncSession,
        tenant_id: UUID,
        reference: EntityReference,
        direction: str,
    ) -> list[TypedRelationshipRecord]:
        try:
            row = await leads_service.get_lead(session, tenant_id, reference.entity_id)
        except LeadNotFoundError as exc:
            raise _not_found() from exc
        lead = row[0]
        result: list[TypedRelationshipRecord] = []
        lead_ref = _reference("crm", "lead", lead.id)
        for field, entity_type, code in (
            ("company_id", "company", "crm.lead_company"),
            ("contact_id", "contact", "crm.lead_contact"),
        ):
            entity_id = getattr(lead, field)
            if entity_id is not None and _allows(direction, "outgoing"):
                result.append(
                    _record(
                        code,
                        lead_ref,
                        _reference("crm", entity_type, entity_id),
                        lead.created_at,
                    )
                )
        if _allows(direction, "incoming"):
            for deal in await deals_service.list_relationship_records_for_lead(
                session, tenant_id, lead.id
            ):
                result.append(
                    _record(
                        "crm.deal_lead",
                        _reference("crm", "deal", deal.id),
                        lead_ref,
                        deal.created_at,
                    )
                )
            for task in await tasks_service.list_relationship_records_for_lead(
                session, tenant_id, lead.id
            ):
                result.append(
                    _record(
                        "tasks.task_lead",
                        _reference("tasks", "task", task.id),
                        lead_ref,
                        task.created_at,
                        created_by=task.creator_id,
                    )
                )
        return result


class _ProviderRegistryView:
    """Read-only compatibility view over trusted Product Registry runtime providers."""

    def __getitem__(self, key: tuple[str, str]) -> EntityProvider:
        from app.modules.product_registry.registry import get_product_provider

        provider = get_product_provider(*key)
        if provider is None:
            raise KeyError(key)
        return cast(EntityProvider, provider)

    def __iter__(self) -> Iterator[tuple[str, str]]:
        from app.modules.product_registry.registry import list_product_provider_keys

        return iter(list_product_provider_keys())

    def __len__(self) -> int:
        from app.modules.product_registry.registry import list_product_provider_keys

        return len(list_product_provider_keys())


PROVIDERS = _ProviderRegistryView()


def get_provider(reference: EntityReference) -> EntityProvider | None:
    """Возвращает provider из runtime-регистрации доверенного Product Registry."""
    from app.modules.product_registry.registry import get_product_provider

    return cast(
        EntityProvider | None,
        get_product_provider(reference.product_code, reference.entity_type),
    )
