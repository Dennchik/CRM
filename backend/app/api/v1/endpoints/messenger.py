"""Транспорт личных и групповых бесед с обязательной проверкой участия."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import get_tenant_db_session, require_core_permission, require_core_product
from app.core.schemas import ListQuery, ListResponse
from app.core.tenant import TenantContext
from app.modules.messenger import inbox, service, timeline
from app.modules.messenger.schemas import (
    ArchiveInput,
    ChatEntryResponse,
    ChatResponse,
    ChatTimelineResponse,
    DirectCreate,
    GroupCreate,
    GroupRename,
    MemberInput,
    MemberResponse,
)
from app.platform_core.workspace.contracts import (
    DiscussionAttention,
    DiscussionMessageCreate,
    DiscussionReadInput,
)

router = APIRouter(
    prefix="/messenger/chats",
    tags=["Messenger"],
    dependencies=[Depends(require_core_product("messenger"))],
)
Session = Annotated[AsyncSession, Depends(get_tenant_db_session)]
Viewer = Annotated[TenantContext, Depends(require_core_permission("messenger.view"))]
Writer = Annotated[TenantContext, Depends(require_core_permission("messenger.send"))]


@router.get("", response_model=ListResponse[ChatResponse])
async def list_chats(
    context: Viewer,
    session: Session,
    page: Annotated[ListQuery, Depends()],
    search: Annotated[str | None, Query(max_length=200)] = None,
    conversation_filter: Literal["all", "unread", "mentions"] = "all",
    include_archived: bool = False,
) -> ListResponse[ChatResponse]:
    items, total = await inbox.list_chats(
        session, context, page.limit, page.offset, search, conversation_filter, include_archived
    )
    return ListResponse(items=items, total=total, limit=page.limit, offset=page.offset)


@router.post("/direct", response_model=ChatResponse, status_code=201)
async def direct(data: DirectCreate, context: Writer, session: Session) -> ChatResponse:
    chat = await service.direct(session, context, data.user_id)
    return await inbox.get_chat(session, context, chat.id)


@router.post("/groups", response_model=ChatResponse, status_code=201)
async def create_group(data: GroupCreate, context: Writer, session: Session) -> ChatResponse:
    chat = await service.create_group(session, context, data)
    return await inbox.get_chat(session, context, chat.id)


@router.get("/{chat_id}", response_model=ChatResponse)
async def get_chat(chat_id: UUID, context: Viewer, session: Session) -> ChatResponse:
    return await inbox.get_chat(session, context, chat_id)


@router.patch("/{chat_id}", response_model=ChatResponse)
async def rename(
    chat_id: UUID, data: GroupRename, context: Writer, session: Session
) -> ChatResponse:
    await service.rename(session, context, chat_id, data.name, data.version)
    return await inbox.get_chat(session, context, chat_id)


@router.get("/{chat_id}/members", response_model=list[MemberResponse])
async def list_members(chat_id: UUID, context: Viewer, session: Session) -> list[MemberResponse]:
    return await timeline.members(session, context, chat_id)


@router.post("/{chat_id}/members", status_code=204)
async def add_member(chat_id: UUID, data: MemberInput, context: Writer, session: Session) -> None:
    await service.add_member(session, context, chat_id, data.user_id)


@router.delete("/{chat_id}/members/{user_id}", status_code=204)
async def remove_member(chat_id: UUID, user_id: UUID, context: Writer, session: Session) -> None:
    await service.remove_member(session, context, chat_id, user_id)


@router.post("/{chat_id}/owner", status_code=204)
async def transfer_owner(
    chat_id: UUID, data: MemberInput, context: Writer, session: Session
) -> None:
    await service.transfer_owner(session, context, chat_id, data.user_id)


@router.post("/{chat_id}/leave", status_code=204)
async def leave(chat_id: UUID, context: Writer, session: Session) -> None:
    await service.leave(session, context, chat_id)


@router.post("/{chat_id}/claim-owner", status_code=204)
async def claim_ownership(chat_id: UUID, context: Writer, session: Session) -> None:
    await service.claim_ownership(session, context, chat_id)


@router.put("/{chat_id}/archive", status_code=204)
async def archive(chat_id: UUID, data: ArchiveInput, context: Viewer, session: Session) -> None:
    await service.archive(session, context, chat_id, data.archived)


@router.get("/{chat_id}/timeline", response_model=ChatTimelineResponse)
async def list_entries(
    chat_id: UUID,
    context: Viewer,
    session: Session,
    before: Annotated[int | None, Query(ge=1, le=9_223_372_036_854_775_807)] = None,
    after: Annotated[int | None, Query(ge=0, le=9_223_372_036_854_775_807)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> ChatTimelineResponse:
    return await timeline.list_entries(
        session, context, chat_id, before=before, after=after, limit=limit
    )


@router.post("/{chat_id}/messages", response_model=ChatEntryResponse, status_code=201)
async def send_message(
    chat_id: UUID, data: DiscussionMessageCreate, context: Writer, session: Session
) -> ChatEntryResponse:
    return ChatEntryResponse.model_validate(
        await timeline.send_message(session, context, chat_id, data)
    )


@router.put("/{chat_id}/read", response_model=DiscussionAttention)
async def mark_read(
    chat_id: UUID, data: DiscussionReadInput, context: Viewer, session: Session
) -> DiscussionAttention:
    return await timeline.mark_read(session, context, chat_id, data.position)
