"""Публичное чтение проектов и количества их задач в проверенной организации."""

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.schemas import ListQuery
from app.modules.tasks.models import Project, Task


async def list_projects(
    session: AsyncSession, tenant_id: UUID, page: ListQuery, search: str | None
) -> tuple[list[tuple[Project, int]], int]:
    conditions = [Project.tenant_id == tenant_id]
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
