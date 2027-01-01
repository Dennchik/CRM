"""Закрытые каналы используют общую ленту, но отдельные права публикации."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.api.v1.deps import require_core_product
from app.api.v1.endpoints.messenger import Session, Viewer, Writer
from app.core.schemas import ListQuery, ListResponse
from app.modules.messenger import inbox, service
from app.modules.messenger.schemas import ChannelCreate, ChannelRoleInput, ChatResponse

router = APIRouter(
    prefix="/messenger/channels",
    tags=["Messenger channels"],
    dependencies=[Depends(require_core_product("messenger"))],
)


@router.get("", response_model=ListResponse[ChatResponse])
async def list_channels(
    context: Viewer,
    session: Session,
    page: Annotated[ListQuery, Depends()],
    search: Annotated[str | None, Query(max_length=200)] = None,
    conversation_filter: Literal["all", "unread", "mentions"] = "all",
    include_archived: bool = False,
) -> ListResponse[ChatResponse]:
    items, total = await inbox.list_chats(
        session,
        context,
        page.limit,
        page.offset,
        search,
        conversation_filter,
        include_archived,
        kind="channel",
    )
    return ListResponse(items=items, total=total, limit=page.limit, offset=page.offset)


@router.post("", response_model=ChatResponse, status_code=201)
async def create_channel(data: ChannelCreate, context: Writer, session: Session) -> ChatResponse:
    chat = await service.create_channel(session, context, data)
    return await inbox.get_chat(session, context, chat.id)


@router.put("/{chat_id}/members/role", status_code=204)
async def set_role(
    chat_id: UUID, data: ChannelRoleInput, context: Writer, session: Session
) -> None:
    await service.set_channel_role(session, context, chat_id, data.user_id, data.role, data.version)
