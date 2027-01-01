"""Рабочий стол объединяет публичные страницы доступных продуктов."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import get_core_verified_tenant_context, get_tenant_db_session
from app.core.tenant import TenantContext
from app.modules.messenger.workspace_contract import list_workspace_discussions as messenger_page
from app.modules.product_registry.service import get_product_access
from app.modules.tasks.workspace_contract import list_workspace_discussions as tasks_page
from app.platform_core.workspace.contracts import WorkspaceDiscussion, WorkspaceDiscussionPage
from app.platform_core.workspace.pagination import decode_cursor, encode_cursor

router = APIRouter(prefix="/workspace/discussions", tags=["Workspace"])


@router.get("", response_model=WorkspaceDiscussionPage)
async def list_discussions(
    context: Annotated[TenantContext, Depends(get_core_verified_tenant_context)],
    session: Annotated[AsyncSession, Depends(get_tenant_db_session)],
    limit: Annotated[int, Query(ge=1, le=100)] = 10,
    search: Annotated[str | None, Query(max_length=200)] = None,
    conversation_filter: Literal["all", "unread", "mentions"] = "all",
    cursor: Annotated[str | None, Query(max_length=2048)] = None,
) -> WorkspaceDiscussionPage:
    position = decode_cursor(cursor)
    rows: list[WorkspaceDiscussion] = []
    total = 0
    for product, permission, provider in (
        ("tasks", "task.view", tasks_page),
        ("messenger", "messenger.view", messenger_page),
    ):
        access = await get_product_access(session, context, product)
        if not access.available or permission not in access.permissions:
            continue
        items, count = await provider(
            session, context, limit + 1, search, conversation_filter, position
        )
        rows.extend(items)
        total += count
    rows.sort(
        key=lambda row: (-row.updated_at.timestamp(), row.product_code, row.kind, str(row.id))
    )
    more = len(rows) > limit
    rows = rows[:limit]
    return WorkspaceDiscussionPage(
        items=rows, total=total, next_cursor=encode_cursor(rows[-1]) if more else None
    )
