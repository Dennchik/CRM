"""Переписка проекта и его действия образуют самостоятельную последовательность."""

from typing import Any
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.entity_lifecycle import ensure_entity_active
from app.core.tenant import TenantContext
from app.modules.audit import service as audit_service
from app.modules.tasks import project_attention
from app.modules.tasks.discussion import prepare_mentions
from app.modules.tasks.project_models import ProjectTimelineEntry as Entry
from app.modules.tasks.project_schemas import ProjectEntryResponse, ProjectTimelineResponse
from app.modules.tasks.timeline_schemas import TaskAttention, TaskMessageCreate, TaskTimelinePreview
from app.platform_core.authorization.permissions import has_permission


def record_event(
    session: AsyncSession,
    context: TenantContext,
    project_id: UUID,
    code: str,
    data: dict[str, Any] | None = None,
) -> None:
    session.add(
        Entry(
            tenant_id=context.tenant_id,
            project_id=project_id,
            kind="event",
            author_id=context.user_id,
            author_name=context.user_name,
            event_code=code,
            event_data=data or {},
            mentions=[],
        )
    )


async def list_entries(
    session: AsyncSession,
    context: TenantContext,
    project_id: UUID,
    *,
    before: int | None = None,
    after: int | None = None,
    limit: int = 50,
) -> ProjectTimelineResponse:
    from app.modules.tasks.projects import require_project

    if before is not None and after is not None:
        raise HTTPException(422, detail="Выберите одно направление чтения ленты.")
    project = await require_project(session, context.tenant_id, project_id)
    query = select(Entry).where(
        Entry.tenant_id == context.tenant_id, Entry.project_id == project_id
    )
    if before is not None:
        query = query.where(Entry.position < before)
    if after is not None:
        query = query.where(Entry.position > after).order_by(Entry.position.asc())
    else:
        query = query.order_by(Entry.position.desc())
    rows = list(await session.scalars(query.limit(limit + 1)))
    has_more = len(rows) > limit
    rows = rows[:limit]
    if after is None:
        rows.reverse()
    return ProjectTimelineResponse(
        items=[ProjectEntryResponse.model_validate(row) for row in rows],
        has_more=has_more,
        can_send=project.archived_at is None and has_permission(context.role_code, "task.manage"),
        attention=(await project_attention.summaries(session, context, [project_id])).get(
            project_id, TaskAttention()
        ),
    )


async def send_message(
    session: AsyncSession, context: TenantContext, project_id: UUID, data: TaskMessageCreate
) -> Entry:
    from app.modules.tasks.projects import require_project

    project = await require_project(session, context.tenant_id, project_id, lock=True)
    existing = await session.scalar(
        select(Entry).where(
            Entry.tenant_id == context.tenant_id,
            Entry.project_id == project_id,
            Entry.author_id == context.user_id,
            Entry.client_message_id == data.client_message_id,
        )
    )
    if existing is not None:
        if existing.body != data.body or {UUID(row["user_id"]) for row in existing.mentions} != set(
            data.mention_ids
        ):
            raise HTTPException(
                409, detail="Этот идентификатор уже использован для другого сообщения."
            )
        return existing
    ensure_entity_active(project, "project")
    mentions = await prepare_mentions(context, data.mention_ids)
    entry = Entry(
        tenant_id=context.tenant_id,
        project_id=project_id,
        kind="message",
        author_id=context.user_id,
        author_name=context.user_name,
        body=data.body,
        client_message_id=data.client_message_id,
        mentions=mentions,
        event_data={},
    )
    session.add(entry)
    project.updated_at = func.clock_timestamp()
    await session.flush()
    await audit_service.record(
        session,
        "project.message_sent",
        actor_id=context.user_id,
        tenant_id=context.tenant_id,
        details={"project_id": str(project_id), "entry_id": str(entry.id)},
    )
    await session.commit()
    return entry


async def latest_previews(
    session: AsyncSession, tenant_id: UUID, project_ids: list[UUID]
) -> dict[UUID, TaskTimelinePreview]:
    if not project_ids:
        return {}
    rows = await session.scalars(
        select(Entry)
        .where(Entry.tenant_id == tenant_id, Entry.project_id.in_(project_ids))
        .distinct(Entry.project_id)
        .order_by(Entry.project_id, Entry.position.desc())
    )
    return {
        row.project_id: TaskTimelinePreview(
            kind=row.kind,
            author_name=row.author_name,
            body=row.body[:180] if row.body else None,
            event_code=row.event_code,
            event_data=row.event_data,
            created_at=row.created_at,
        )
        for row in rows
    }
