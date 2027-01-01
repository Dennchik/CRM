"""Единый список обсуждений задач и проектов с общей пагинацией."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import func, literal, or_, select, union_all
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.schemas import ListQuery
from app.core.tenant import TenantContext
from app.modules.tasks import attention, project_attention, project_timeline, timeline
from app.modules.tasks.models import Project, Task, TaskParticipant
from app.modules.tasks.timeline_models import TaskTimelineEntry
from app.modules.tasks.timeline_schemas import TaskAttention, TaskTimelinePreview
from app.platform_core.workspace.contracts import DiscussionCursor
from app.platform_core.workspace.pagination import after_cursor


class DiscussionSummary(BaseModel):
    id: UUID
    kind: Literal["task", "project"]
    title: str
    updated_at: datetime
    last_entry: TaskTimelinePreview | None = None
    unread_count: int = 0
    mention_count: int = 0


async def list_discussions(
    session: AsyncSession,
    context: TenantContext,
    page: ListQuery,
    search: str | None,
    mode: str,
    *,
    cursor: DiscussionCursor | None = None,
) -> tuple[list[DiscussionSummary], int]:
    uid, tid = context.user_id, context.tenant_id
    mine = or_(
        Task.owner_id == uid,
        Task.creator_id == uid,
        Task.id.in_(
            select(TaskParticipant.task_id).where(
                TaskParticipant.tenant_id == tid, TaskParticipant.user_id == uid
            )
        ),
        Task.id.in_(
            select(TaskTimelineEntry.task_id).where(
                TaskTimelineEntry.tenant_id == tid,
                TaskTimelineEntry.mentions.contains([{"user_id": str(uid)}]),
            )
        ),
    )
    task_query = select(Task.id, literal("task").label("kind"), Task.title, Task.updated_at).where(
        Task.tenant_id == tid, Task.archived_at.is_(None), mine
    )
    project_query = select(
        Project.id,
        literal("project").label("kind"),
        Project.name.label("title"),
        Project.updated_at,
    ).where(Project.tenant_id == tid, Project.archived_at.is_(None))
    if search:
        task_query = task_query.where(Task.title.ilike(f"%{search}%"))
        project_query = project_query.where(Project.name.ilike(f"%{search}%"))
    if mode in {"unread", "mentions"}:
        task_query = task_query.where(attention.conversation_condition(tid, uid, mode))
        project_query = project_query.where(
            project_attention.conversation_condition(tid, uid, mode)
        )
    combined = union_all(task_query, project_query).subquery()
    total = int(await session.scalar(select(func.count()).select_from(combined)) or 0)
    query = select(combined)
    if cursor:
        query = query.where(
            after_cursor(combined.c.updated_at, combined.c.kind, combined.c.id, "tasks", cursor)
        )
    rows = (
        await session.execute(
            query.order_by(combined.c.updated_at.desc(), combined.c.kind, combined.c.id)
            .offset(page.offset)
            .limit(page.limit)
        )
    ).all()
    task_ids = [row.id for row in rows if row.kind == "task"]
    project_ids = [row.id for row in rows if row.kind == "project"]
    task_counts = await attention.summaries(session, context, task_ids)
    project_counts = await project_attention.summaries(session, context, project_ids)
    task_previews = await timeline.latest_previews(session, tid, task_ids)
    project_previews = await project_timeline.latest_previews(session, tid, project_ids)
    result = []
    for row in rows:
        counts = (task_counts if row.kind == "task" else project_counts).get(
            row.id, TaskAttention()
        )
        previews = task_previews if row.kind == "task" else project_previews
        result.append(
            DiscussionSummary(
                id=row.id,
                kind=row.kind,
                title=row.title,
                updated_at=row.updated_at,
                last_entry=previews.get(row.id),
                unread_count=counts.unread_count,
                mention_count=counts.mention_count,
            )
        )
    return result, total
