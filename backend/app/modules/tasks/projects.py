"""Публичное чтение проектов и количества их задач в проверенной организации."""

from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.entity_lifecycle import ensure_entity_active, set_entity_archive_state
from app.core.schemas import ListQuery
from app.core.tenant import TenantContext
from app.modules.audit import service as audit_service
from app.modules.tasks.models import Project, Task
from app.modules.tasks.project_schemas import ProjectCreate, ProjectUpdate
from app.modules.tasks.project_timeline import record_event


async def list_projects(
    session: AsyncSession,
    tenant_id: UUID,
    page: ListQuery,
    search: str | None,
    include_archived: bool = False,
    user_id: UUID | None = None,
    conversation_filter: str = "all",
) -> tuple[list[tuple[Project, int]], int]:
    conditions = [Project.tenant_id == tenant_id]
    if user_id and conversation_filter in {"unread", "mentions"}:
        from app.modules.tasks.project_attention import conversation_condition

        conditions.append(conversation_condition(tenant_id, user_id, conversation_filter))
    if not include_archived:
        conditions.append(Project.archived_at.is_(None))
    if search:
        conditions.append(Project.name.ilike(f"%{search}%"))
    total = await session.scalar(select(func.count()).select_from(Project).where(*conditions))
    counts = (
        select(func.count(Task.id))
        .where(
            Task.tenant_id == tenant_id, Task.project_id == Project.id, Task.archived_at.is_(None)
        )
        .correlate(Project)
        .scalar_subquery()
    )
    rows = (
        await session.execute(
            select(Project, counts)
            .where(*conditions)
            .order_by(Project.name, Project.id)
            .offset(page.offset)
            .limit(page.limit)
        )
    ).all()
    return [(row[0], int(row[1])) for row in rows], int(total or 0)


async def require_project(
    session: AsyncSession, tenant_id: UUID, project_id: UUID, *, lock: bool = False
) -> Project:
    query = select(Project).where(Project.tenant_id == tenant_id, Project.id == project_id)
    if lock:
        query = query.with_for_update()
    project = await session.scalar(query)
    if project is None:
        raise HTTPException(404, detail="Проект не найден.")
    return project


async def lock_names(session: AsyncSession, tenant_id: UUID) -> None:
    # Общий порядок для всех путей создания и переименования, включая старое поле задачи.
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"),
        {"key": f"project-names:{tenant_id}"},
    )


async def get_or_create(session: AsyncSession, context: TenantContext, name: str) -> Project:
    await lock_names(session, context.tenant_id)
    clean = ProjectCreate(name=name).name
    project = await session.scalar(
        select(Project)
        .where(Project.tenant_id == context.tenant_id, func.lower(Project.name) == clean.lower())
        .order_by(Project.id)
        .with_for_update()
    )
    if project is not None:
        ensure_entity_active(project, "project")
        return project
    project = Project(
        tenant_id=context.tenant_id, name=clean, creator_id=context.user_id, version=1
    )
    session.add(project)
    await session.flush()
    record_event(session, context, project.id, "project.created")
    return project


async def create_project(
    session: AsyncSession, context: TenantContext, data: ProjectCreate
) -> Project:
    await lock_names(session, context.tenant_id)
    existing = await session.scalar(
        select(Project.id).where(
            Project.tenant_id == context.tenant_id, func.lower(Project.name) == data.name.lower()
        )
    )
    if existing is not None:
        raise HTTPException(
            409, detail="Проект с таким названием уже существует. Проверьте также архив."
        )
    project = Project(
        tenant_id=context.tenant_id, creator_id=context.user_id, version=1, **data.model_dump()
    )
    session.add(project)
    await session.flush()
    record_event(session, context, project.id, "project.created")
    await audit_service.record(
        session,
        "project.created",
        actor_id=context.user_id,
        tenant_id=context.tenant_id,
        details={"project_id": str(project.id)},
    )
    await session.commit()
    await session.refresh(project)
    return project


async def update_project(
    session: AsyncSession, context: TenantContext, project_id: UUID, data: ProjectUpdate
) -> Project:
    await lock_names(session, context.tenant_id)
    project = await require_project(session, context.tenant_id, project_id, lock=True)
    ensure_entity_active(project, "project")
    check_version(project, data.version)
    duplicate = await session.scalar(
        select(Project.id).where(
            Project.tenant_id == context.tenant_id,
            Project.id != project_id,
            func.lower(Project.name) == data.name.lower(),
        )
    )
    if duplicate is not None:
        raise HTTPException(409, detail="Проект с таким названием уже существует.")
    fields = [
        key
        for key in ("name", "description")
        if key in data.model_fields_set and getattr(project, key) != getattr(data, key)
    ]
    if fields:
        for key in fields:
            setattr(project, key, getattr(data, key))
        project.version += 1
        project.updated_at = func.clock_timestamp()
        record_event(session, context, project_id, "project.updated", {"fields": fields})
        await audit_service.record(
            session,
            "project.updated",
            actor_id=context.user_id,
            tenant_id=context.tenant_id,
            details={"project_id": str(project_id), "fields": fields},
        )
    await session.commit()
    await session.refresh(project)
    return project


def check_version(project: Project, version: int) -> None:
    if project.version != version:
        raise HTTPException(409, detail="Проект уже изменён. Обновите его перед сохранением.")


async def archive_project(
    session: AsyncSession, context: TenantContext, project_id: UUID, version: int, *, archived: bool
) -> Project:
    project = await require_project(session, context.tenant_id, project_id, lock=True)
    check_version(project, version)
    if (project.archived_at is not None) != archived:
        await set_entity_archive_state(
            session,
            context,
            project,
            entity_type="project",
            display_name=project.name,
            archived=archived,
        )
        project.version += 1
        project.updated_at = func.clock_timestamp()
        code = "project.archived" if archived else "project.restored"
        record_event(session, context, project_id, code)
    await session.commit()
    await session.refresh(project)
    return project


async def task_count(session: AsyncSession, tenant_id: UUID, project_id: UUID) -> int:
    return int(
        await session.scalar(
            select(func.count(Task.id)).where(
                Task.tenant_id == tenant_id,
                Task.project_id == project_id,
                Task.archived_at.is_(None),
            )
        )
        or 0
    )
