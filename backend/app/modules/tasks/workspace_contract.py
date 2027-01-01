"""Публичная ограниченная страница обсуждений продукта задач."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.schemas import ListQuery
from app.core.tenant import TenantContext
from app.modules.tasks.discussion_index import list_discussions
from app.platform_core.workspace.contracts import DiscussionCursor, WorkspaceDiscussion


async def list_workspace_discussions(
    session: AsyncSession,
    context: TenantContext,
    limit: int,
    search: str | None,
    mode: str,
    cursor: DiscussionCursor | None,
) -> tuple[list[WorkspaceDiscussion], int]:
    rows, total = await list_discussions(
        session, context, ListQuery(limit=limit), search, mode, cursor=cursor
    )
    return [WorkspaceDiscussion(product_code="tasks", **row.model_dump()) for row in rows], total
