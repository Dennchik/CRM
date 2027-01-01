"""Публичная страница: только беседы текущего участника организации."""

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenant import TenantContext
from app.modules.messenger import inbox
from app.modules.messenger.models import Chat
from app.platform_core.workspace.contracts import DiscussionCursor, WorkspaceDiscussion
from app.platform_core.workspace.pagination import after_cursor


async def list_workspace_discussions(
    session: AsyncSession,
    context: TenantContext,
    limit: int,
    search: str | None,
    mode: str,
    cursor: DiscussionCursor | None,
) -> tuple[list[WorkspaceDiscussion], int]:
    query = inbox.statement(context, search, mode, kind="all")
    total = int(await session.scalar(select(func.count()).select_from(query.subquery())) or 0)
    if cursor:
        query = query.where(after_cursor(Chat.updated_at, Chat.kind, Chat.id, "messenger", cursor))
    rows = (
        await session.execute(
            query.order_by(Chat.updated_at.desc(), Chat.kind, Chat.id).limit(limit)
        )
    ).all()
    chats = await inbox.hydrate(session, context, list(rows))
    return [
        WorkspaceDiscussion(product_code="messenger", **row.model_dump()) for row in chats
    ], total
