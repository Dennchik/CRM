from datetime import UTC, datetime
from typing import cast
from uuid import UUID

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.entity_lifecycle import ArchivableEntity
from app.core.query import apply_list_options
from app.core.schemas import ListQuery
from app.core.tenant import TenantContext
from app.modules.activities.contracts import CompletedTaskActivity, WarehouseDocumentActivity
from app.modules.activities.errors import ActivityNotFoundError, CommentNotFoundError
from app.modules.activities.models import Activity, Comment
from app.modules.activities.schemas import ActivityCreate, CommentCreate
from app.modules.audit import service as audit_service
from app.modules.companies import service as companies_service
from app.modules.companies.models import Company
from app.modules.contacts import service as contacts_service
from app.modules.contacts.models import Contact
from app.modules.deals import service as deals_service
from app.modules.deals.models import Deal
from app.modules.leads import service as leads_service
from app.modules.leads.models import Lead
from app.platform_core.identity import directory as identity_directory

ActivityRow = tuple[Activity, str | None, str | None, str | None, str | None]


async def _validate_links(
    session: AsyncSession,
    tenant_id: UUID,
    deal_id: UUID | None,
    company_id: UUID | None,
    contact_id: UUID | None,
    lead_id: UUID | None,
) -> None:
    if deal_id is not None:
        await deals_service.get_deal(session, tenant_id, deal_id)
    if company_id is not None:
        await companies_service.get_company(session, tenant_id, company_id)
    if contact_id is not None:
        await contacts_service.get_contact(session, tenant_id, contact_id)
    if lead_id is not None:
        await leads_service.get_lead(session, tenant_id, lead_id)


async def _author_name(tenant_id: UUID, user_id: UUID) -> str | None:
    return await identity_directory.get_user_name(tenant_id, user_id)


def _activity_statement(
    activity_id: UUID | None, tenant_id: UUID
) -> Select[Activity, str, str, str, str]:
    statement = (
        select(
            Activity,
            func.coalesce(Deal.title, Activity.deal_title_snapshot),
            func.coalesce(Company.name, Activity.company_name_snapshot),
            func.coalesce(Contact.full_name, Activity.contact_name_snapshot),
            func.coalesce(Lead.title, Activity.lead_title_snapshot),
        )
        .outerjoin(Deal, (Deal.id == Activity.deal_id) & (Deal.tenant_id == Activity.tenant_id))
        .outerjoin(
            Company, (Company.id == Activity.company_id) & (Company.tenant_id == Activity.tenant_id)
        )
        .outerjoin(
            Contact, (Contact.id == Activity.contact_id) & (Contact.tenant_id == Activity.tenant_id)
        )
        .outerjoin(Lead, (Lead.id == Activity.lead_id) & (Lead.tenant_id == Activity.tenant_id))
        .where(Activity.tenant_id == tenant_id)
    )
    if activity_id is not None:
        statement = statement.where(Activity.id == activity_id)
    return statement


def _activity_row(row: object) -> ActivityRow:
    return (row[0], row[1], row[2], row[3], row[4])  # type: ignore[index]


async def create_activity(
    session: AsyncSession, context: TenantContext, data: ActivityCreate
) -> ActivityRow:
    await _validate_links(
        session, context.tenant_id, data.deal_id, data.company_id, data.contact_id, data.lead_id
    )
    activity = Activity(
        tenant_id=context.tenant_id,
        author_id=context.user_id,
        author_name=await _author_name(context.tenant_id, context.user_id),
        happened_at=data.happened_at or datetime.now(UTC),
        **data.model_dump(exclude={"happened_at"}),
    )
    session.add(activity)
    await audit_service.record(
        session,
        "activity.created",
        actor_id=context.user_id,
        tenant_id=context.tenant_id,
        details={
            "kind": activity.kind,
            "deal_id": str(activity.deal_id) if activity.deal_id else None,
        },
    )
    await session.commit()
    row = (await session.execute(_activity_statement(activity.id, context.tenant_id))).first()
    assert row is not None
    return _activity_row(row)


async def record_task_completion_activity(
    session: AsyncSession,
    tenant_id: UUID,
    command: CompletedTaskActivity,
) -> UUID | None:
    """Создаёт одну активность; транзакцией управляет обработчик доставки платформы."""
    targets: dict[str, UUID] = {}
    # Единый порядок типов исключает встречное взятие блокировок целей.
    for model, field in (
        (Company, "company_id"),
        (Contact, "contact_id"),
        (Deal, "deal_id"),
        (Lead, "lead_id"),
    ):
        target_id = getattr(command, field)
        if target_id is None:
            continue
        row = await session.scalar(
            select(model)
            .where(model.tenant_id == tenant_id, model.id == target_id)
            .with_for_update(read=True)
        )
        if row is not None and cast(ArchivableEntity, row).archived_at is None:
            targets[field] = target_id
    if not targets:
        await audit_service.record(
            session,
            "interaction.delivery_skipped",
            tenant_id=tenant_id,
            actor_id=command.actor_id,
            details={
                "code": "tasks.completion_activity",
                "reason": "no_available_targets",
                "source_event_id": str(command.source_event_id),
                "task_id": str(command.task_id),
            },
        )
        return None
    activity = Activity(
        tenant_id=tenant_id,
        kind="note",
        description=f"Завершена задача «{command.task_title}».",
        happened_at=command.completed_at,
        author_id=command.actor_id,
        author_name=await _author_name(tenant_id, command.actor_id),
        **targets,
    )
    session.add(activity)
    await session.flush()
    await audit_service.record(
        session,
        "activity.task_completion_recorded",
        tenant_id=tenant_id,
        actor_id=command.actor_id,
        details={
            "activity_id": str(activity.id),
            "source_event_id": str(command.source_event_id),
            "task_id": str(command.task_id),
            "code": "tasks.completion_activity",
        },
    )
    return activity.id


async def record_warehouse_document_activity(
    session: AsyncSession, tenant_id: UUID, command: WarehouseDocumentActivity
) -> list[UUID]:
    """По одной записи каждой прямой цели; общая транзакция принадлежит получателю."""
    identifiers: list[UUID] = []
    # Проверяем весь контракт до первой записи; ссылки не предоставляют права чтения.
    unique = {(target.entity_type, target.entity_id) for target in command.targets}
    if any(
        target.product_code != "crm" or target.entity_type not in {"company", "deal"}
        for target in command.targets
    ):
        raise ValueError("Складской сценарий поддерживает компании и сделки.")
    author_name = await _author_name(tenant_id, command.actor_id)
    for kind, identifier in sorted(unique):
        model = Company if kind == "company" else Deal
        row = await session.scalar(
            select(model)
            .where(model.tenant_id == tenant_id, model.id == identifier)
            .with_for_update(read=True)
        )
        if row is None or cast(ArchivableEntity, row).archived_at is not None:
            continue
        operation_label = "Проведён" if command.operation == "posted" else "Сторнирован"
        activity = Activity(
            tenant_id=tenant_id,
            kind="note",
            description=f"{operation_label} складской документ № {command.number}.",
            happened_at=command.happened_at,
            author_id=command.actor_id,
            author_name=author_name,
            **{f"{kind}_id": identifier},
        )
        session.add(activity)
        await session.flush()
        identifiers.append(activity.id)
    await audit_service.record(
        session,
        "activity.warehouse_document_recorded",
        tenant_id=tenant_id,
        actor_id=command.actor_id,
        details={
            "code": "warehouse.document_activity",
            "source_event_id": str(command.source_event_id),
            "document_id": str(command.document_id),
            "activity_ids": [str(value) for value in identifiers],
        },
    )
    return identifiers


async def list_activities(
    session: AsyncSession,
    tenant_id: UUID,
    query: ListQuery,
    kind: str | None = None,
    deal_id: UUID | None = None,
    company_id: UUID | None = None,
    contact_id: UUID | None = None,
    lead_id: UUID | None = None,
) -> tuple[list[ActivityRow], int]:
    conditions = [Activity.tenant_id == tenant_id]
    if kind is not None:
        conditions.append(Activity.kind == kind)
    if deal_id is not None:
        conditions.append(Activity.deal_id == deal_id)
    if company_id is not None:
        conditions.append(Activity.company_id == company_id)
    if contact_id is not None:
        conditions.append(Activity.contact_id == contact_id)
    if lead_id is not None:
        conditions.append(Activity.lead_id == lead_id)
    statement = apply_list_options(
        _activity_statement(None, tenant_id).where(*conditions),
        Activity,
        query,
        allowed_sort={"happened_at", "kind", "created_at", "author_name"},
        default_sort="happened_at",
    )
    rows = (await session.execute(statement)).all()
    total = await session.scalar(select(func.count()).select_from(Activity).where(*conditions))
    return [_activity_row(row) for row in rows], total or 0


async def delete_activity(session: AsyncSession, context: TenantContext, activity_id: UUID) -> None:
    activity = await session.scalar(
        select(Activity).where(Activity.id == activity_id, Activity.tenant_id == context.tenant_id)
    )
    if activity is None:
        raise ActivityNotFoundError()
    await audit_service.record(
        session,
        "activity.deleted",
        actor_id=context.user_id,
        tenant_id=context.tenant_id,
        details={"activity_id": str(activity.id), "kind": activity.kind},
    )
    await session.delete(activity)
    await session.commit()


async def create_comment(
    session: AsyncSession, context: TenantContext, data: CommentCreate
) -> Comment:
    await _validate_links(
        session,
        context.tenant_id,
        data.deal_id,
        data.company_id,
        data.contact_id,
        data.lead_id,
    )
    comment = Comment(
        tenant_id=context.tenant_id,
        author_id=context.user_id,
        author_name=await _author_name(context.tenant_id, context.user_id),
        **data.model_dump(),
    )
    session.add(comment)
    await audit_service.record(
        session,
        "comment.created",
        actor_id=context.user_id,
        tenant_id=context.tenant_id,
        details={"body_length": len(comment.body)},
    )
    await session.commit()
    await session.refresh(comment)
    return comment


async def list_comments(
    session: AsyncSession,
    tenant_id: UUID,
    query: ListQuery,
    deal_id: UUID | None = None,
    company_id: UUID | None = None,
    contact_id: UUID | None = None,
    lead_id: UUID | None = None,
    target_type: str | None = None,
    target_name: str | None = None,
) -> tuple[list[Comment], int]:
    conditions = [Comment.tenant_id == tenant_id]
    if deal_id is not None:
        conditions.append(Comment.deal_id == deal_id)
    if company_id is not None:
        conditions.append(Comment.company_id == company_id)
    if contact_id is not None:
        conditions.append(Comment.contact_id == contact_id)
    if lead_id is not None:
        conditions.append(Comment.lead_id == lead_id)
    if target_type is not None and target_name is not None:
        conditions.extend((Comment.target_type == target_type, Comment.target_name == target_name))
    statement = apply_list_options(
        select(Comment).where(*conditions),
        Comment,
        query,
        allowed_sort={"created_at"},
        default_sort="created_at",
    )
    rows = list(await session.scalars(statement))
    total = await session.scalar(select(func.count()).select_from(Comment).where(*conditions))
    return rows, total or 0


async def delete_comment(session: AsyncSession, context: TenantContext, comment_id: UUID) -> None:
    comment = await session.scalar(
        select(Comment).where(Comment.id == comment_id, Comment.tenant_id == context.tenant_id)
    )
    if comment is None:
        raise CommentNotFoundError()
    await audit_service.record(
        session,
        "comment.deleted",
        actor_id=context.user_id,
        tenant_id=context.tenant_id,
        details={"comment_id": str(comment.id)},
    )
    await session.delete(comment)
    await session.commit()
