"""Личное прочтение и упоминания самостоятельного чата проекта."""

from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import Select, and_, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.core.tenant import TenantContext
from app.modules.tasks.models import Project
from app.modules.tasks.project_models import ProjectReadState as ReadState
from app.modules.tasks.project_models import ProjectTimelineEntry as Entry
from app.modules.tasks.timeline_schemas import TaskAttention


def unread_entries(tenant_id: UUID, user_id: UUID) -> Select[UUID]:
    cursor = (
        select(ReadState.position)
        .where(
            ReadState.tenant_id == tenant_id,
            ReadState.project_id == Entry.project_id,
            ReadState.user_id == user_id,
        )
        .correlate(Entry)
        .scalar_subquery()
    )
    return select(Entry.project_id).where(
        Entry.tenant_id == tenant_id,
        Entry.author_id != user_id,
        Entry.position > func.coalesce(cursor, 0),
    )


def conversation_condition(tenant_id: UUID, user_id: UUID, mode: str) -> ColumnElement[bool]:
    statement = unread_entries(tenant_id, user_id)
    if mode == "mentions":
        statement = statement.where(Entry.mentions.contains([{"user_id": str(user_id)}]))
    return Project.id.in_(statement)


async def summaries(
    session: AsyncSession, context: TenantContext, project_ids: list[UUID]
) -> dict[UUID, TaskAttention]:
    if not project_ids:
        return {}
    rows = await session.execute(
        select(
            Entry.project_id,
            func.count().label("unread_count"),
            func.count()
            .filter(Entry.mentions.contains([{"user_id": str(context.user_id)}]))
            .label("mention_count"),
        )
        .where(
            Entry.tenant_id == context.tenant_id,
            Entry.project_id.in_(project_ids),
            Entry.id.in_(
                unread_entries(context.tenant_id, context.user_id).with_only_columns(Entry.id)
            ),
        )
        .group_by(Entry.project_id)
    )
    result = {
        project_id: TaskAttention(unread_count=unread, mention_count=mentions)
        for project_id, unread, mentions in rows
    }
    cursors = await session.execute(
        select(ReadState.project_id, ReadState.position).where(
            ReadState.tenant_id == context.tenant_id,
            ReadState.user_id == context.user_id,
            ReadState.project_id.in_(project_ids),
        )
    )
    for project_id, position in cursors:
        result.setdefault(project_id, TaskAttention()).read_position = position
    return result


async def mark_read(
    session: AsyncSession, context: TenantContext, project_id: UUID, position: int
) -> TaskAttention:
    # Блокировка проекта согласована с записью его самостоятельной ленты.
    from app.modules.tasks.projects import require_project

    await require_project(session, context.tenant_id, project_id, lock=True)
    existing = await session.scalar(
        select(Entry.position).where(
            Entry.tenant_id == context.tenant_id,
            Entry.project_id == project_id,
            Entry.position == position,
        )
    )
    if existing is None:
        raise HTTPException(422, detail="Запись не принадлежит обсуждению проекта.")
    statement = insert(ReadState).values(
        tenant_id=context.tenant_id,
        project_id=project_id,
        user_id=context.user_id,
        position=position,
    )
    await session.execute(
        statement.on_conflict_do_update(
            index_elements=[ReadState.tenant_id, ReadState.project_id, ReadState.user_id],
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
    return (await summaries(session, context, [project_id])).get(project_id, TaskAttention())
