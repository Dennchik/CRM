from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Any, cast
from uuid import UUID

from sqlalchemy import Row, Select, case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.core.entity_lifecycle import ensure_entity_active, set_entity_archive_state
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
from app.modules.leads import service as leads_service
from app.modules.leads.models import Lead
from app.modules.relationships.lifecycle import prepare_endpoint_deletion
from app.modules.relationships.schemas import EntityReference
from app.modules.tasks.errors import (
    ProjectNameRequiredError,
    TagNameInvalidError,
    TaskNotFoundError,
    TaskTagNotFoundError,
    TaskTemplateNameTakenError,
    TaskTemplateNotFoundError,
)
from app.modules.tasks.events import publish_task_completion
from app.modules.tasks.models import (
    Project,
    Tag,
    Task,
    TaskParticipant,
    TaskTag,
    TaskTemplate,
)
from app.modules.tasks.schemas import (
    TaskCreate,
    TaskTemplateCreate,
    TaskTemplateUpdate,
    TaskUpdate,
)
from app.modules.tasks.timeline import changed_fields, record_event
from app.platform_core.identity import directory as identity_directory

BaseTaskRow = tuple[
    Task, str | None, str | None, str | None, str | None, str | None, str | None, str | None
]
TaskQueryRow = tuple[Task, str | None, str | None, str | None, str | None, str | None]
TaskRow = tuple[
    Task,
    str | None,
    str | None,
    str | None,
    str | None,
    str | None,
    str | None,
    str | None,
    list[UUID],
    list[UUID],
    list[Tag],
]


async def _with_participants(
    session: AsyncSession, tenant_id: UUID, rows: Sequence[Row[*TaskQueryRow]]
) -> list[TaskRow]:
    base_rows = [_row_to_tuple(row) for row in rows]
    user_ids = {
        user_id
        for row in base_rows
        for user_id in (row[0].owner_id, row[0].creator_id)
        if user_id is not None
    }
    user_names = await identity_directory.get_user_names(tenant_id, user_ids)
    base_rows = [
        (
            row[0],
            user_names.get(row[0].owner_id) if row[0].owner_id is not None else None,
            user_names.get(row[0].creator_id) if row[0].creator_id is not None else None,
            *row[3:],
        )
        for row in base_rows
    ]
    task_ids = [row[0].id for row in base_rows]
    participants: dict[UUID, dict[str, list[UUID]]] = {}
    tags: dict[UUID, list[Tag]] = {}
    if task_ids:
        result = await session.execute(
            select(TaskParticipant.task_id, TaskParticipant.user_id, TaskParticipant.role).where(
                TaskParticipant.tenant_id == tenant_id, TaskParticipant.task_id.in_(task_ids)
            )
        )
        for task_id, user_id, role in result:
            participants.setdefault(task_id, {"helper": [], "observer": []})[role].append(user_id)
        tag_rows = await session.execute(
            select(TaskTag.task_id, Tag)
            .join(Tag, Tag.id == TaskTag.tag_id)
            .where(TaskTag.tenant_id == tenant_id, TaskTag.task_id.in_(task_ids))
            .order_by(Tag.name, Tag.id)
        )
        for task_id, tag in tag_rows:
            tags.setdefault(task_id, []).append(tag)
    return [
        (
            *row,
            participants.get(row[0].id, {}).get("helper", []),
            participants.get(row[0].id, {}).get("observer", []),
            tags.get(row[0].id, []),
        )
        for row in base_rows
    ]


async def _replace_participants(
    session: AsyncSession,
    context: TenantContext,
    task_id: UUID,
    helper_ids: list[UUID],
    observer_ids: list[UUID],
) -> None:
    await identity_directory.ensure_active_members(context.tenant_id, helper_ids + observer_ids)
    existing = list(
        await session.scalars(
            select(TaskParticipant).where(
                TaskParticipant.tenant_id == context.tenant_id, TaskParticipant.task_id == task_id
            )
        )
    )
    for participant in existing:
        await session.delete(participant)
    await session.flush()
    for role, user_ids in (("helper", helper_ids), ("observer", observer_ids)):
        for user_id in set(user_ids):
            session.add(
                TaskParticipant(
                    tenant_id=context.tenant_id, task_id=task_id, user_id=user_id, role=role
                )
            )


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
        await identity_directory.ensure_active_member(context.tenant_id, owner_id)
    if deal_id is not None:
        deal, *_ = await deals_service.get_deal(session, context.tenant_id, deal_id)
        ensure_entity_active(deal, "deal")
    if company_id is not None:
        company = await companies_service.get_company(session, context.tenant_id, company_id)
        ensure_entity_active(company, "company")
    if contact_id is not None:
        contact = await contacts_service.get_contact(session, context.tenant_id, contact_id)
        ensure_entity_active(contact, "contact")
    if lead_id is not None:
        lead, *_ = await leads_service.get_lead(session, context.tenant_id, lead_id)
        ensure_entity_active(lead, "lead")


def _row_statement(
    task_id: UUID | None, tenant_id: UUID
) -> tuple[Select[*TaskQueryRow], dict[str, Any]]:
    statement = (
        select(
            Task,
            Deal.title,
            Company.name,
            Contact.full_name,
            Lead.title,
            Project.name,
        )
        .outerjoin(Deal, Deal.id == Task.deal_id)
        .outerjoin(Project, Project.id == Task.project_id)
        .outerjoin(Company, Company.id == Task.company_id)
        .outerjoin(Contact, Contact.id == Task.contact_id)
        .outerjoin(Lead, Lead.id == Task.lead_id)
        .where(Task.tenant_id == tenant_id)
    )
    if task_id is not None:
        statement = statement.where(Task.id == task_id)
    # Первый по алфавиту тег задачи: сортировка колонки «Теги» без join,
    # чтобы строки не дублировались при нескольких тегах.
    first_tag = (
        select(Tag.name)
        .join(TaskTag, TaskTag.tag_id == Tag.id)
        .where(TaskTag.task_id == Task.id, TaskTag.tenant_id == tenant_id)
        .order_by(Tag.name, Tag.id)
        .limit(1)
        .correlate(Task)
        .scalar_subquery()
    )
    # Сортировка по связям — те же выражения, что и в выборке.
    return cast(Select[*TaskQueryRow], statement), {
        "project_name": Project.name,
        "tag_name": first_tag,
    }


def _row_to_tuple(row: Row[*TaskQueryRow]) -> BaseTaskRow:
    return (
        row[0],
        None,
        None,
        row[1],
        row[2],
        row[3],
        row[4],
        row[5],
    )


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
    project = None
    if data.project_id:
        from app.modules.tasks import projects

        await projects.lock_names(session, context.tenant_id)
        project = await projects.require_project(
            session, context.tenant_id, data.project_id, lock=True
        )
        ensure_entity_active(project, "project")
    values = data.model_dump(exclude={"helper_ids", "observer_ids", "project_id"})
    task = Task(tenant_id=context.tenant_id, creator_id=context.user_id, **values)
    if task.status == "done":
        task.completed_at = datetime.now(UTC)
    session.add(task)
    await session.flush()
    await _replace_participants(session, context, task.id, data.helper_ids, data.observer_ids)
    record_event(session, context, task.id, "task.created", {"status": task.status})
    if project:
        await _assign_project(session, context, task, project)
    await audit_service.record(
        session,
        "task.created",
        actor_id=context.user_id,
        tenant_id=context.tenant_id,
        details={"title": task.title, "status": task.status, "priority": task.priority},
    )
    if task.status == "done":
        await publish_task_completion(session, context, task)
    await session.commit()
    return await get_task(session, context.tenant_id, task.id)


async def get_task(session: AsyncSession, tenant_id: UUID, task_id: UUID) -> TaskRow:
    statement, _ = _row_statement(task_id, tenant_id)
    row = (await session.execute(statement)).first()
    if row is None:
        raise TaskNotFoundError()
    return (await _with_participants(session, tenant_id, [row]))[0]


async def list_tasks(
    session: AsyncSession,
    tenant_id: UUID,
    query: ListQuery,
    search: str | None = None,
    statuses: Sequence[str] | None = None,
    priority: str | None = None,
    deal_id: UUID | None = None,
    roles: Sequence[str] | None = None,
    user_id: UUID | None = None,
    due_filter: str | None = None,
    include_archived: bool = False,
    project_id: UUID | None = None,
    conversation_filter: str | None = None,
) -> tuple[list[TaskRow], int]:
    conditions = [Task.tenant_id == tenant_id]
    if conversation_filter in {"unread", "mentions"} and user_id:
        from app.modules.tasks.attention import conversation_condition

        conditions.append(conversation_condition(tenant_id, user_id, conversation_filter))
    if not include_archived:
        conditions.append(Task.archived_at.is_(None))
    if search:
        conditions.append(Task.title.ilike(f"%{search}%"))
    if statuses:
        conditions.append(Task.status.in_(statuses))
    if priority is not None:
        conditions.append(Task.priority == priority)
    if deal_id is not None:
        conditions.append(Task.deal_id == deal_id)
    if project_id is not None:
        conditions.append(Task.project_id == project_id)
    if due_filter:
        today = date.today()
        conditions.append(Task.status.notin_(("done", "canceled")))
        if due_filter == "overdue":
            conditions.append(Task.due_date < today)
        else:
            conditions.extend((Task.due_date >= today, Task.due_date <= today + timedelta(days=3)))
    if roles and user_id:
        role_conditions: list[ColumnElement[bool]] = []
        if conversation_filter is not None:
            from app.modules.tasks.timeline_models import TaskTimelineEntry

            role_conditions.append(
                Task.id.in_(
                    select(TaskTimelineEntry.task_id).where(
                        TaskTimelineEntry.tenant_id == tenant_id,
                        TaskTimelineEntry.mentions.contains([{"user_id": str(user_id)}]),
                    )
                )
            )
        if "doer" in roles:
            role_conditions.append(Task.owner_id == user_id)
        if "assigner" in roles:
            role_conditions.append(Task.creator_id == user_id)
        for role in ("helper", "observer"):
            if role in roles:
                role_conditions.append(
                    Task.id.in_(
                        select(TaskParticipant.task_id).where(
                            TaskParticipant.tenant_id == tenant_id,
                            TaskParticipant.user_id == user_id,
                            TaskParticipant.role == role,
                        )
                    )
                )
        conditions.append(or_(*role_conditions))
    base_statement, sort_expressions = _row_statement(None, tenant_id)
    if query.sort_by in {"owner_name", "creator_name"}:
        task_user_rows = await session.execute(
            select(Task.owner_id, Task.creator_id).where(*conditions)
        )
        user_ids = {
            user_id
            for owner_id, creator_id in task_user_rows
            for user_id in (owner_id, creator_id)
            if user_id is not None
        }
        user_names = await identity_directory.get_user_names(tenant_id, user_ids)
        ordered_user_ids = sorted(
            user_names,
            key=lambda user_id: (user_names[user_id].casefold(), str(user_id)),
        )
        user_ranks = {user_id: rank for rank, user_id in enumerate(ordered_user_ids)}
        sort_column = Task.owner_id if query.sort_by == "owner_name" else Task.creator_id
        sort_expressions[query.sort_by] = (
            case(user_ranks, value=sort_column, else_=len(user_ranks))
            if user_ranks
            else sort_column
        )
    statement = apply_list_options(
        # order_by добавляется: закреплённые задачи идут выше любой сортировки.
        base_statement.where(*conditions).order_by(Task.is_pinned.desc()),
        Task,
        query,
        allowed_sort={
            "title",
            "status",
            "priority",
            "due_date",
            "created_at",
            "updated_at",
            "owner_name",
            "creator_name",
            "project_name",
            "tag_name",
        },
        default_sort="created_at",
        sort_expressions=sort_expressions,
    )
    rows = (await session.execute(statement)).all()
    total = await session.scalar(select(func.count()).select_from(Task).where(*conditions))
    return await _with_participants(session, tenant_id, list(rows)), total or 0


async def list_task_templates(
    session: AsyncSession,
    tenant_id: UUID,
    query: ListQuery,
    search: str | None = None,
) -> tuple[list[TaskTemplate], int]:
    conditions = [TaskTemplate.tenant_id == tenant_id]
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        conditions.append(or_(TaskTemplate.name.ilike(pattern), TaskTemplate.title.ilike(pattern)))
    statement = apply_list_options(
        select(TaskTemplate).where(*conditions),
        TaskTemplate,
        query,
        allowed_sort={"name", "title", "status", "priority", "created_at", "updated_at"},
        default_sort="name",
    )
    rows = list((await session.scalars(statement)).all())
    total = await session.scalar(select(func.count()).select_from(TaskTemplate).where(*conditions))
    return rows, total or 0


async def _get_task_template_entity(
    session: AsyncSession, tenant_id: UUID, template_id: UUID
) -> TaskTemplate:
    template = await session.scalar(
        select(TaskTemplate).where(
            TaskTemplate.id == template_id, TaskTemplate.tenant_id == tenant_id
        )
    )
    if template is None:
        raise TaskTemplateNotFoundError()
    return template


async def get_task_template(
    session: AsyncSession, tenant_id: UUID, template_id: UUID
) -> TaskTemplate:
    return await _get_task_template_entity(session, tenant_id, template_id)


async def _ensure_task_template_name_free(
    session: AsyncSession,
    tenant_id: UUID,
    name: str,
    exclude_id: UUID | None = None,
) -> None:
    conditions = [TaskTemplate.tenant_id == tenant_id, TaskTemplate.name == name]
    if exclude_id is not None:
        conditions.append(TaskTemplate.id != exclude_id)
    if await session.scalar(select(TaskTemplate.id).where(*conditions)) is not None:
        raise TaskTemplateNameTakenError()


async def create_task_template(
    session: AsyncSession, context: TenantContext, data: TaskTemplateCreate
) -> TaskTemplate:
    await _ensure_task_template_name_free(session, context.tenant_id, data.name)
    template = TaskTemplate(tenant_id=context.tenant_id, **data.model_dump())
    session.add(template)
    await audit_service.record(
        session,
        "task_template.created",
        actor_id=context.user_id,
        tenant_id=context.tenant_id,
        details={"name": template.name, "title": template.title},
    )
    await session.commit()
    await session.refresh(template)
    return template


async def update_task_template(
    session: AsyncSession,
    context: TenantContext,
    template_id: UUID,
    data: TaskTemplateUpdate,
) -> TaskTemplate:
    template = await _get_task_template_entity(session, context.tenant_id, template_id)
    changes = data.model_dump(exclude_unset=True)
    new_name = changes.get("name")
    if new_name is not None and new_name != template.name:
        await _ensure_task_template_name_free(session, context.tenant_id, new_name, template.id)
    for field, value in changes.items():
        setattr(template, field, value)
    await audit_service.record(
        session,
        "task_template.updated",
        actor_id=context.user_id,
        tenant_id=context.tenant_id,
        details={"template_id": str(template.id), "fields": sorted(changes)},
    )
    await session.commit()
    await session.refresh(template)
    return template


async def delete_task_template(
    session: AsyncSession, context: TenantContext, template_id: UUID
) -> None:
    template = await _get_task_template_entity(session, context.tenant_id, template_id)
    await audit_service.record(
        session,
        "task_template.deleted",
        actor_id=context.user_id,
        tenant_id=context.tenant_id,
        details={"template_id": str(template.id), "name": template.name},
    )
    await session.delete(template)
    await session.commit()


async def update_task(
    session: AsyncSession, context: TenantContext, task_id: UUID, data: TaskUpdate
) -> TaskRow:
    await lock_task_for_lifecycle(session, context.tenant_id, task_id)
    task_row = await get_task(session, context.tenant_id, task_id)
    task = task_row[0]
    ensure_entity_active(task, "task")
    changes = data.model_dump(exclude_unset=True)
    event_data = changed_fields(task, changes)
    for field, previous in (("helper_ids", task_row[8]), ("observer_ids", task_row[9])):
        if field in changes:
            fields = event_data["fields"]
            if changes[field] is None or set(changes[field]) == set(previous):
                event_data["fields"] = [item for item in fields if item != field]
    helper_ids = changes.pop("helper_ids", None)
    observer_ids = changes.pop("observer_ids", None)
    await _validate_refs(
        session,
        context,
        changes.get("owner_id"),
        changes.get("deal_id"),
        changes.get("company_id"),
        changes.get("contact_id"),
        changes.get("lead_id"),
    )
    old_status = task.status
    new_status = changes.get("status")
    if new_status is not None and new_status != task.status:
        # completed_at отражает факт закрытия: ставится при переходе в done,
        # снимается при возврате из done.
        task.completed_at = datetime.now(UTC) if new_status == "done" else None
    for field, value in changes.items():
        setattr(task, field, value)
    if helper_ids is not None or observer_ids is not None:
        await _replace_participants(
            session,
            context,
            task_id,
            helper_ids if helper_ids is not None else task_row[8],
            observer_ids if observer_ids is not None else task_row[9],
        )
    await audit_service.record(
        session,
        "task.updated",
        actor_id=context.user_id,
        tenant_id=context.tenant_id,
        details={"task_id": str(task.id), "fields": sorted(changes), "status": task.status},
    )
    if old_status != "done" and task.status == "done":
        await publish_task_completion(session, context, task)
    if event_data["fields"]:
        task.updated_at = func.clock_timestamp()
        record_event(session, context, task_id, "task.updated", event_data)
    await session.commit()
    # updated_at вычисляется БД: без refresh lazy-загрузка упала бы в async-сессии.
    await session.refresh(task)
    return await get_task(session, context.tenant_id, task_id)


async def archive_task(session: AsyncSession, context: TenantContext, task_id: UUID) -> TaskRow:
    await lock_task_for_lifecycle(session, context.tenant_id, task_id)
    task = (await get_task(session, context.tenant_id, task_id))[0]
    was_archived = task.archived_at is not None
    await set_entity_archive_state(
        session, context, task, entity_type="task", display_name=task.title, archived=True
    )
    if not was_archived:
        task.updated_at = func.clock_timestamp()
        record_event(session, context, task_id, "task.archived")
    await session.commit()
    return await get_task(session, context.tenant_id, task_id)


async def restore_task(session: AsyncSession, context: TenantContext, task_id: UUID) -> TaskRow:
    await lock_task_for_lifecycle(session, context.tenant_id, task_id)
    task = (await get_task(session, context.tenant_id, task_id))[0]
    was_archived = task.archived_at is not None
    await set_entity_archive_state(
        session, context, task, entity_type="task", display_name=task.title, archived=False
    )
    if was_archived:
        task.updated_at = func.clock_timestamp()
        record_event(session, context, task_id, "task.restored")
    await session.commit()
    return await get_task(session, context.tenant_id, task_id)


async def delete_task(session: AsyncSession, context: TenantContext, task_id: UUID) -> None:
    task = (await get_task(session, context.tenant_id, task_id))[0]
    await prepare_endpoint_deletion(
        session,
        context,
        EntityReference(product_code="tasks", entity_type="task", entity_id=task.id),
    )
    await audit_service.record(
        session,
        "task.deleted",
        actor_id=context.user_id,
        tenant_id=context.tenant_id,
        details={"task_id": str(task.id), "title": task.title},
    )
    await session.delete(task)
    await session.commit()


async def _get_task_entity(session: AsyncSession, tenant_id: UUID, task_id: UUID) -> Task:
    task = await session.scalar(select(Task).where(Task.id == task_id, Task.tenant_id == tenant_id))
    if task is None:
        raise TaskNotFoundError()
    ensure_entity_active(task, "task")
    return task


async def _assign_project(
    session: AsyncSession, context: TenantContext, task: Task, project: Project | None
) -> None:
    from app.modules.tasks.project_timeline import record_event as project_event

    target_id = project.id if project else None
    if task.project_id == target_id:
        return
    ids = {value for value in (task.project_id, target_id) if value is not None}
    # Две параллельные перестановки задач блокируют проекты в одном порядке.
    locked = list(
        await session.scalars(
            select(Project)
            .where(Project.tenant_id == context.tenant_id, Project.id.in_(ids))
            .order_by(Project.id)
            .with_for_update()
        )
    )
    by_id = {row.id: row for row in locked}
    if project:
        ensure_entity_active(by_id[project.id], "project")
    if task.project_id in by_id:
        old = by_id[task.project_id]
        old.updated_at = func.clock_timestamp()
        project_event(
            session,
            context,
            old.id,
            "project.task_removed",
            {"task_id": str(task.id), "title": task.title},
        )
    if project:
        by_id[project.id].updated_at = func.clock_timestamp()
        project_event(
            session,
            context,
            project.id,
            "project.task_added",
            {"task_id": str(task.id), "title": task.title},
        )
    task.project_id = target_id
    task.updated_at = func.clock_timestamp()
    record_event(
        session,
        context,
        task.id,
        "task.project_set" if project else "task.project_cleared",
        {"name": project.name} if project else None,
    )
    await audit_service.record(
        session,
        "task.project_set" if project else "task.project_cleared",
        actor_id=context.user_id,
        tenant_id=context.tenant_id,
        details={"task_id": str(task.id), "project_id": str(target_id) if target_id else None},
    )


async def set_project(
    session: AsyncSession, context: TenantContext, task_id: UUID, name: str
) -> TaskRow:
    from app.modules.tasks import projects

    await lock_task_for_lifecycle(session, context.tenant_id, task_id)
    task = await _get_task_entity(session, context.tenant_id, task_id)
    if not name.strip():
        raise ProjectNameRequiredError()
    project = await projects.get_or_create(session, context, name)
    await _assign_project(session, context, task, project)
    await session.commit()
    return await get_task(session, context.tenant_id, task_id)


async def set_project_by_id(
    session: AsyncSession, context: TenantContext, task_id: UUID, project_id: UUID
) -> TaskRow:
    from app.modules.tasks import projects

    await lock_task_for_lifecycle(session, context.tenant_id, task_id)
    task = await _get_task_entity(session, context.tenant_id, task_id)
    await projects.lock_names(session, context.tenant_id)
    project = await projects.require_project(session, context.tenant_id, project_id)
    await _assign_project(session, context, task, project)
    await session.commit()
    return await get_task(session, context.tenant_id, task_id)


async def clear_project(session: AsyncSession, context: TenantContext, task_id: UUID) -> TaskRow:
    from app.modules.tasks.projects import lock_names

    await lock_task_for_lifecycle(session, context.tenant_id, task_id)
    task = await _get_task_entity(session, context.tenant_id, task_id)
    await lock_names(session, context.tenant_id)
    await _assign_project(session, context, task, None)
    await session.commit()
    return await get_task(session, context.tenant_id, task_id)


async def add_tag(
    session: AsyncSession, context: TenantContext, task_id: UUID, name: str
) -> list[Tag]:
    await lock_task_for_lifecycle(session, context.tenant_id, task_id)
    task = await _get_task_entity(session, context.tenant_id, task_id)
    clean = name.strip()
    if not clean or len(clean) > 100:
        raise TagNameInvalidError()
    tag = await session.scalar(
        select(Tag).where(func.lower(Tag.name) == clean.lower(), Tag.tenant_id == context.tenant_id)
    )
    if tag is None:
        tag = Tag(tenant_id=context.tenant_id, name=clean)
        session.add(tag)
        await session.flush()
    linked = await session.scalar(
        select(TaskTag.id).where(
            TaskTag.task_id == task.id,
            TaskTag.tag_id == tag.id,
            TaskTag.tenant_id == context.tenant_id,
        )
    )
    if linked is None:
        session.add(TaskTag(tenant_id=context.tenant_id, task_id=task.id, tag_id=tag.id))
        task.updated_at = func.clock_timestamp()
        record_event(session, context, task_id, "task.tag_added", {"name": tag.name})
        await audit_service.record(
            session,
            "task.tag_added",
            actor_id=context.user_id,
            tenant_id=context.tenant_id,
            details={"task_id": str(task.id), "tag_name": tag.name},
        )
    await session.commit()
    rows = await session.execute(
        select(Tag)
        .join(TaskTag, TaskTag.tag_id == Tag.id)
        .where(TaskTag.task_id == task.id, TaskTag.tenant_id == context.tenant_id)
        .order_by(Tag.name, Tag.id)
    )
    return list(rows.scalars())


async def remove_tag(
    session: AsyncSession, context: TenantContext, task_id: UUID, tag_id: UUID
) -> list[Tag]:
    await lock_task_for_lifecycle(session, context.tenant_id, task_id)
    task = await _get_task_entity(session, context.tenant_id, task_id)
    link = await session.scalar(
        select(TaskTag).where(
            TaskTag.task_id == task.id,
            TaskTag.tag_id == tag_id,
            TaskTag.tenant_id == context.tenant_id,
        )
    )
    if link is None:
        raise TaskTagNotFoundError()
    await session.delete(link)
    task.updated_at = func.clock_timestamp()
    record_event(session, context, task_id, "task.tag_removed")
    await audit_service.record(
        session,
        "task.tag_removed",
        actor_id=context.user_id,
        tenant_id=context.tenant_id,
        details={"task_id": str(task.id), "tag_id": str(tag_id)},
    )
    await session.commit()
    rows = await session.execute(
        select(Tag)
        .join(TaskTag, TaskTag.tag_id == Tag.id)
        .where(TaskTag.task_id == task.id, TaskTag.tenant_id == context.tenant_id)
        .order_by(Tag.name, Tag.id)
    )
    return list(rows.scalars())


async def list_relationship_records_for_deal(
    session: AsyncSession, tenant_id: UUID, deal_id: UUID
) -> list[Task]:
    """Публичная выборка задач, связанных с указанной сделкой."""
    return list(
        await session.scalars(
            select(Task)
            .where(Task.tenant_id == tenant_id, Task.deal_id == deal_id)
            .order_by(Task.created_at.desc(), Task.id)
        )
    )


async def list_relationship_records_for_company(
    session: AsyncSession, tenant_id: UUID, company_id: UUID
) -> list[Task]:
    """Публичная выборка задач, связанных с указанной компанией."""
    return list(
        await session.scalars(
            select(Task)
            .where(Task.tenant_id == tenant_id, Task.company_id == company_id)
            .order_by(Task.created_at.desc(), Task.id)
        )
    )


async def list_relationship_records_for_contact(
    session: AsyncSession, tenant_id: UUID, contact_id: UUID
) -> list[Task]:
    """Публичная выборка задач, связанных с указанным контактом."""
    return list(
        await session.scalars(
            select(Task)
            .where(Task.tenant_id == tenant_id, Task.contact_id == contact_id)
            .order_by(Task.created_at.desc(), Task.id)
        )
    )


async def list_relationship_records_for_lead(
    session: AsyncSession, tenant_id: UUID, lead_id: UUID
) -> list[Task]:
    """Публичная выборка задач, связанных с указанным лидом."""
    return list(
        await session.scalars(
            select(Task)
            .where(Task.tenant_id == tenant_id, Task.lead_id == lead_id)
            .order_by(Task.created_at.desc(), Task.id)
        )
    )


async def lock_task_for_lifecycle(session: AsyncSession, tenant_id: UUID, task_id: UUID) -> None:
    task = await session.scalar(
        select(Task).where(Task.id == task_id, Task.tenant_id == tenant_id).with_for_update()
    )
    if task is None:
        raise TaskNotFoundError()
