from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.query import apply_list_options
from app.core.schemas import ListQuery
from app.core.tenant import TenantContext
from app.modules.audit import service as audit_service
from app.modules.companies import service as companies_service
from app.modules.companies.models import Company
from app.modules.contacts import service as contacts_service
from app.modules.contacts.models import Contact
from app.modules.deals import service as deals_service
from app.modules.deals.models import Deal
from app.modules.identity_access import service as identity_service
from app.modules.identity_access.models import User
from app.modules.leads import service as leads_service
from app.modules.leads.models import Lead
from app.modules.tasks.errors import TaskNotFoundError
from app.modules.tasks.models import Task
from app.modules.tasks.schemas import TaskCreate, TaskUpdate

TaskRow = tuple[Task, str | None, str | None, str | None, str | None, str | None]


async def _validate_refs(
    session: AsyncSession,
    context: TenantContext,
    owner_id: UUID | None,
    deal_id: UUID | None,
    company_id: UUID | None,
    contact_id: UUID | None,
    lead_id: UUID | None,
) -> None:
    if owner_id is not None:
        await identity_service.ensure_active_member(session, context.tenant_id, owner_id)
    if deal_id is not None:
        await deals_service.get_deal(session, context.tenant_id, deal_id)
    if company_id is not None:
        await companies_service.get_company(session, context.tenant_id, company_id)
    if contact_id is not None:
        await contacts_service.get_contact(session, context.tenant_id, contact_id)
    if lead_id is not None:
        await leads_service.get_lead(session, context.tenant_id, lead_id)


def _row_statement(task_id: UUID | None, tenant_id: UUID) -> Select[Task, str, str, str, str, str]:
    statement = (
        select(
            Task,
            User.full_name,
            Deal.title,
            Company.name,
            Contact.full_name,
            Lead.title,
        )
        .outerjoin(User, User.id == Task.owner_id)
        .outerjoin(Deal, Deal.id == Task.deal_id)
        .outerjoin(Company, Company.id == Task.company_id)
        .outerjoin(Contact, Contact.id == Task.contact_id)
        .outerjoin(Lead, Lead.id == Task.lead_id)
        .where(Task.tenant_id == tenant_id)
    )
    if task_id is not None:
        statement = statement.where(Task.id == task_id)
    return statement


def _row_to_tuple(row: object) -> TaskRow:
    return (row[0], row[1], row[2], row[3], row[4], row[5])  # type: ignore[index]


async def create_task(session: AsyncSession, context: TenantContext, data: TaskCreate) -> TaskRow:
    await _validate_refs(
        session,
        context,
        data.owner_id,
        data.deal_id,
        data.company_id,
        data.contact_id,
        data.lead_id,
    )
    task = Task(tenant_id=context.tenant_id, **data.model_dump())
    if task.status == "done":
        task.completed_at = datetime.now(UTC)
    session.add(task)
    await audit_service.record(
        session,
        "task.created",
        actor_id=context.user_id,
        tenant_id=context.tenant_id,
        details={"title": task.title, "status": task.status, "priority": task.priority},
    )
    await session.commit()
    return await get_task(session, context.tenant_id, task.id)


async def get_task(session: AsyncSession, tenant_id: UUID, task_id: UUID) -> TaskRow:
    row = (await session.execute(_row_statement(task_id, tenant_id))).first()
    if row is None:
        raise TaskNotFoundError()
    return _row_to_tuple(row)


async def list_tasks(
    session: AsyncSession,
    tenant_id: UUID,
    query: ListQuery,
    search: str | None = None,
    status: str | None = None,
    priority: str | None = None,
    deal_id: UUID | None = None,
) -> tuple[list[TaskRow], int]:
    conditions = [Task.tenant_id == tenant_id]
    if search:
        conditions.append(Task.title.ilike(f"%{search}%"))
    if status is not None:
        conditions.append(Task.status == status)
    if priority is not None:
        conditions.append(Task.priority == priority)
    if deal_id is not None:
        conditions.append(Task.deal_id == deal_id)
    statement = apply_list_options(
        _row_statement(None, tenant_id).where(*conditions),
        Task,
        query,
        allowed_sort={"title", "status", "priority", "due_date", "created_at", "updated_at"},
        default_sort="created_at",
    )
    rows = (await session.execute(statement)).all()
    total = await session.scalar(select(func.count()).select_from(Task).where(*conditions))
    return [_row_to_tuple(row) for row in rows], total or 0


async def update_task(
    session: AsyncSession, context: TenantContext, task_id: UUID, data: TaskUpdate
) -> TaskRow:
    task, _, _, _, _, _ = await get_task(session, context.tenant_id, task_id)
    changes = data.model_dump(exclude_unset=True)
    await _validate_refs(
        session,
        context,
        changes.get("owner_id"),
        changes.get("deal_id"),
        changes.get("company_id"),
        changes.get("contact_id"),
        changes.get("lead_id"),
    )
    new_status = changes.get("status")
    if new_status is not None and new_status != task.status:
        # completed_at отражает факт закрытия: ставится при переходе в done,
        # снимается при возврате из done.
        task.completed_at = datetime.now(UTC) if new_status == "done" else None
    for field, value in changes.items():
        setattr(task, field, value)
    await audit_service.record(
        session,
        "task.updated",
        actor_id=context.user_id,
        tenant_id=context.tenant_id,
        details={"task_id": str(task.id), "fields": sorted(changes), "status": task.status},
    )
    await session.commit()
    # updated_at вычисляется БД: без refresh lazy-загрузка упала бы в async-сессии.
    await session.refresh(task)
    return await get_task(session, context.tenant_id, task_id)


async def delete_task(session: AsyncSession, context: TenantContext, task_id: UUID) -> None:
    task, _, _, _, _, _ = await get_task(session, context.tenant_id, task_id)
    await audit_service.record(
        session,
        "task.deleted",
        actor_id=context.user_id,
        tenant_id=context.tenant_id,
        details={"task_id": str(task.id), "title": task.title},
    )
    await session.delete(task)
    await session.commit()
