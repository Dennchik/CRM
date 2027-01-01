"""Лента задачи: одна транзакция с изменением, курсоры и идемпотентная отправка."""

from datetime import date
from typing import Any
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.entity_lifecycle import ensure_entity_active
from app.core.tenant import TenantContext
from app.modules.audit import service as audit_service
from app.modules.tasks import attention
from app.modules.tasks.discussion import prepare_mentions
from app.modules.tasks.errors import TaskNotFoundError
from app.modules.tasks.models import Task
from app.modules.tasks.timeline_models import TaskTimelineEntry as Entry
from app.modules.tasks.timeline_schemas import (
    TaskAttention,
    TaskMessageCreate,
    TaskTimelineEntryResponse,
    TaskTimelinePreview,
    TaskTimelineResponse,
)
from app.platform_core.authorization.permissions import has_permission

EVENT_FIELDS = frozenset(
    {
        "title",
        "description",
        "status",
        "priority",
        "due_date",
        "time_spent_minutes",
        "is_pinned",
        "owner_id",
        "helper_ids",
        "observer_ids",
        "deal_id",
        "company_id",
        "contact_id",
        "lead_id",
    }
)
VALUE_FIELDS = frozenset(
    {"title", "status", "priority", "due_date", "time_spent_minutes", "is_pinned"}
)


def changed_fields(task: Task, changes: dict[str, Any]) -> dict[str, Any]:
    """В события не копируются описания, переписка и внутренние сведения аудита."""
    fields = sorted(
        field
        for field in changes
        if field in EVENT_FIELDS and getattr(task, field, None) != changes[field]
    )
    values = {}
    for field in fields:
        if field in VALUE_FIELDS:
            before, after = getattr(task, field, None), changes[field]
            values[field] = {
                "before": before.isoformat() if isinstance(before, date) else before,
                "after": after.isoformat() if isinstance(after, date) else after,
            }
    return {"fields": fields, "changes": values}


def record_event(
    session: AsyncSession,
    context: TenantContext,
    task_id: UUID,
    code: str,
    data: dict[str, Any] | None = None,
) -> None:
    # Commit принадлежит команде задачи: ошибка откатывает и изменение, и событие.
    session.add(
        Entry(
            tenant_id=context.tenant_id,
            task_id=task_id,
            kind="event",
            author_id=context.user_id,
            author_name=context.user_name,
            event_code=code,
            event_data=data or {},
            body=None,
            client_message_id=None,
        )
    )


async def require_task(
    session: AsyncSession,
    tenant_id: UUID,
    task_id: UUID,
    *,
    lock: bool = False,
) -> Task:
    statement = select(Task).where(Task.tenant_id == tenant_id, Task.id == task_id)
    if lock:
        statement = statement.with_for_update()
    task = await session.scalar(statement)
    if task is None:
        raise TaskNotFoundError()
    return task


async def list_entries(
    session: AsyncSession,
    context: TenantContext,
    task_id: UUID,
    *,
    before: int | None = None,
    after: int | None = None,
    limit: int = 50,
) -> TaskTimelineResponse:
    if before is not None and after is not None:
        raise HTTPException(422, detail="Выберите одно направление чтения ленты.")
    task = await require_task(session, context.tenant_id, task_id)
    statement = select(Entry).where(Entry.tenant_id == context.tenant_id, Entry.task_id == task_id)
    if before is not None:
        statement = statement.where(Entry.position < before)
    if after is not None:
        statement = statement.where(Entry.position > after).order_by(Entry.position.asc())
    else:
        statement = statement.order_by(Entry.position.desc())
    rows = list(await session.scalars(statement.limit(limit + 1)))
    has_more = len(rows) > limit
    rows = rows[:limit]
    if after is None:
        rows.reverse()
    return TaskTimelineResponse(
        items=[TaskTimelineEntryResponse.model_validate(row) for row in rows],
        has_more=has_more,
        can_send=task.archived_at is None and has_permission(context.role_code, "task.manage"),
        attention=(await attention.summaries(session, context, [task_id])).get(
            task_id, TaskAttention()
        ),
    )


async def send_message(
    session: AsyncSession,
    context: TenantContext,
    task_id: UUID,
    data: TaskMessageCreate,
) -> Entry:
    # Блокировка строки задачи задаёт порядок фиксации сообщений и действий внутри диалога.
    task = await require_task(session, context.tenant_id, task_id, lock=True)
    existing = await session.scalar(
        select(Entry).where(
            Entry.tenant_id == context.tenant_id,
            Entry.task_id == task_id,
            Entry.author_id == context.user_id,
            Entry.client_message_id == data.client_message_id,
        )
    )
    if existing is not None:
        if existing.body != data.body or {
            UUID(item["user_id"]) for item in (getattr(existing, "mentions", None) or [])
        } != set(data.mention_ids):
            raise HTTPException(
                409,
                detail={
                    "code": "task_message_id_conflict",
                    "message": "Этот идентификатор уже использован для другого сообщения.",
                },
            )
        return existing
    ensure_entity_active(task, "task")
    mentions = await prepare_mentions(context, data.mention_ids)
    entry = Entry(
        tenant_id=context.tenant_id,
        task_id=task_id,
        kind="message",
        author_id=context.user_id,
        author_name=context.user_name,
        body=data.body,
        client_message_id=data.client_message_id,
        event_code=None,
        event_data={},
        mentions=mentions,
    )
    session.add(entry)
    task.updated_at = func.clock_timestamp()
    await session.flush()
    await audit_service.record(
        session,
        "task.message_sent",
        actor_id=context.user_id,
        tenant_id=context.tenant_id,
        details={"task_id": str(task_id), "entry_id": str(entry.id)},
    )
    await session.commit()
    return entry


async def latest_previews(
    session: AsyncSession,
    tenant_id: UUID,
    task_ids: list[UUID],
) -> dict[UUID, TaskTimelinePreview]:
    if not task_ids:
        return {}
    rows = await session.scalars(
        select(Entry)
        .where(Entry.tenant_id == tenant_id, Entry.task_id.in_(task_ids))
        .distinct(Entry.task_id)
        .order_by(Entry.task_id, Entry.position.desc())
    )
    return {
        row.task_id: TaskTimelinePreview(
            kind=row.kind,
            author_name=row.author_name,
            body=row.body[:180] if row.body else None,
            event_code=row.event_code,
            event_data=row.event_data,
            created_at=row.created_at,
        )
        for row in rows
    }
