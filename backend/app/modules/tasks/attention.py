"""Личное прочтение и упоминания без изменения общей задачи."""

from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import Select, and_, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.core.tenant import TenantContext
from app.modules.tasks.models import Task
from app.modules.tasks.timeline_models import TaskReadState as ReadState
from app.modules.tasks.timeline_models import TaskTimelineEntry as Entry
from app.modules.tasks.timeline_schemas import TaskAttention


def unread_entries(tenant_id: UUID, user_id: UUID) -> Select[UUID]:
    cursor = (
        select(ReadState.position)
        .where(
            ReadState.tenant_id == tenant_id,
            ReadState.task_id == Entry.task_id,
            ReadState.user_id == user_id,
        )
        .correlate(Entry)
        .scalar_subquery()
    )
    return select(Entry.task_id).where(
        Entry.tenant_id == tenant_id,
        Entry.author_id != user_id,
        Entry.position > func.coalesce(cursor, 0),
    )


def conversation_condition(tenant_id: UUID, user_id: UUID, mode: str) -> ColumnElement[bool]:
    statement = unread_entries(tenant_id, user_id)
    if mode == "mentions":
        statement = statement.where(Entry.mentions.contains([{"user_id": str(user_id)}]))
    return Task.id.in_(statement)


async def summaries(
    session: AsyncSession, context: TenantContext, task_ids: list[UUID]
) -> dict[UUID, TaskAttention]:
    if not task_ids:
        return {}
    rows = await session.execute(
        select(
            Entry.task_id,
            func.count().label("unread_count"),
            func.count()
            .filter(Entry.mentions.contains([{"user_id": str(context.user_id)}]))
            .label("mention_count"),
        )
        .where(
            Entry.tenant_id == context.tenant_id,
            Entry.task_id.in_(task_ids),
            Entry.id.in_(
                unread_entries(context.tenant_id, context.user_id).with_only_columns(Entry.id)
            ),
        )
        .group_by(Entry.task_id)
    )
    result = {
        task_id: TaskAttention(unread_count=unread, mention_count=mentions)
        for task_id, unread, mentions in rows
    }
    cursors = await session.execute(
        select(ReadState.task_id, ReadState.position).where(
            ReadState.tenant_id == context.tenant_id,
            ReadState.user_id == context.user_id,
            ReadState.task_id.in_(task_ids),
        )
    )
    for task_id, position in cursors:
        result.setdefault(task_id, TaskAttention()).read_position = position
    return result


async def mark_read(
    session: AsyncSession, context: TenantContext, task_id: UUID, position: int
) -> TaskAttention:
    # Тот же замок, что у записи ленты, исключает гонку с незавершённым сообщением.
    from app.modules.tasks.timeline import require_task

    await require_task(session, context.tenant_id, task_id, lock=True)
    existing = await session.scalar(
        select(Entry.position).where(
            Entry.tenant_id == context.tenant_id,
            Entry.task_id == task_id,
            Entry.position == position,
        )
    )
    if existing is None:
        raise HTTPException(422, detail="Запись не принадлежит обсуждению задачи.")
    statement = insert(ReadState).values(
        tenant_id=context.tenant_id,
        task_id=task_id,
        user_id=context.user_id,
        position=position,
    )
    await session.execute(
        statement.on_conflict_do_update(
            index_elements=[ReadState.tenant_id, ReadState.task_id, ReadState.user_id],
            set_={
                "position": func.greatest(ReadState.position, statement.excluded.position),
                "updated_at": func.clock_timestamp(),
            },
            where=and_(
                ReadState.tenant_id == context.tenant_id, ReadState.user_id == context.user_id
            ),
        )
    )
    await session.commit()
    return (await summaries(session, context, [task_id])).get(task_id, TaskAttention())
