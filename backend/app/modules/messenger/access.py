"""Членство в беседе обязательно даже для администратора организации."""

from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenant import TenantContext
from app.modules.messenger.models import Chat, ChatMember
from app.platform_core.identity import directory


async def require_chat(
    session: AsyncSession, context: TenantContext, chat_id: UUID, *, lock: bool = False
) -> tuple[Chat, ChatMember]:
    if lock:
        present = await session.scalar(
            select(ChatMember.user_id).where(
                ChatMember.tenant_id == context.tenant_id,
                ChatMember.chat_id == chat_id,
                ChatMember.user_id == context.user_id,
                ChatMember.is_active.is_(True),
            )
        )
        if present is None:
            raise HTTPException(404, detail="Беседа не найдена или участие прекращено.")
        chat = await session.scalar(
            select(Chat)
            .where(Chat.tenant_id == context.tenant_id, Chat.id == chat_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        member = await session.scalar(
            select(ChatMember)
            .where(
                ChatMember.tenant_id == context.tenant_id,
                ChatMember.chat_id == chat_id,
                ChatMember.user_id == context.user_id,
                ChatMember.is_active.is_(True),
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        # Читаем участие после ожидания замка, чтобы исключённый участник не написал сообщение.
        if chat is None or member is None:
            raise HTTPException(404, detail="Беседа не найдена или участие прекращено.")
        return chat, member
    query = (
        select(Chat, ChatMember)
        .join(
            ChatMember, (ChatMember.tenant_id == Chat.tenant_id) & (ChatMember.chat_id == Chat.id)
        )
        .where(
            Chat.tenant_id == context.tenant_id,
            Chat.id == chat_id,
            ChatMember.user_id == context.user_id,
            ChatMember.is_active.is_(True),
        )
    )
    row = (await session.execute(query)).one_or_none()
    if row is None:
        raise HTTPException(404, detail="Беседа не найдена или участие прекращено.")
    return row[0], row[1]


async def active_members(session: AsyncSession, tenant_id: UUID, chat_id: UUID) -> list[ChatMember]:
    return list(
        await session.scalars(
            select(ChatMember)
            .where(
                ChatMember.tenant_id == tenant_id,
                ChatMember.chat_id == chat_id,
                ChatMember.is_active.is_(True),
            )
            .order_by(ChatMember.joined_at, ChatMember.user_id)
        )
    )


def require_owner(chat: Chat, member: ChatMember) -> None:
    if chat.kind not in {"group", "channel"} or member.role != "owner":
        raise HTTPException(403, detail="Управление доступно только владельцу.")


async def can_send(context: TenantContext, chat: Chat, members: list[ChatMember]) -> bool:
    if chat.kind == "channel":
        return any(
            row.user_id == context.user_id and row.role in {"owner", "editor"} for row in members
        )
    if chat.kind == "group":
        return True
    partners = [row.user_id for row in members if row.user_id != context.user_id]
    return len(partners) == 1 and bool(
        await directory.get_active_user_names(context.tenant_id, partners)
    )
