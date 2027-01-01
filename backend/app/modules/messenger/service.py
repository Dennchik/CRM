"""Создание бесед и изменение состава сериализуются блокировкой беседы."""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenant import TenantContext
from app.modules.audit import service as audit
from app.modules.messenger.access import active_members, require_chat, require_owner
from app.modules.messenger.models import Chat, ChatEntry, ChatMember
from app.modules.messenger.schemas import ChannelCreate, GroupCreate
from app.platform_core.identity import directory


def event(
    session: AsyncSession,
    context: TenantContext,
    chat: Chat,
    code: str,
    data: dict[str, Any] | None = None,
) -> None:
    session.add(
        ChatEntry(
            tenant_id=context.tenant_id,
            chat_id=chat.id,
            kind="event",
            author_id=context.user_id,
            author_name=context.user_name,
            event_code=code,
            event_data=data or {},
            mentions=[],
        )
    )
    chat.updated_at = func.clock_timestamp()


async def record_audit(
    session: AsyncSession,
    context: TenantContext,
    chat_id: UUID,
    code: str,
    target: UUID | None = None,
) -> None:
    details = {"chat_id": str(chat_id)}
    if target:
        details["target_user_id"] = str(target)
    await audit.record(
        session, code, actor_id=context.user_id, tenant_id=context.tenant_id, details=details
    )


async def direct(session: AsyncSession, context: TenantContext, user_id: UUID) -> Chat:
    if user_id == context.user_id:
        raise HTTPException(422, detail="Выберите другого сотрудника.")
    ids = sorted((context.user_id, user_id), key=str)
    names = await directory.get_active_user_names(context.tenant_id, ids)
    if set(names) != set(ids):
        raise HTTPException(422, detail="Сотрудник недоступен в текущей организации.")
    key = ":".join(str(value) for value in ids)
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"),
        {"key": f"messenger:{context.tenant_id}:{key}"},
    )
    chat = await session.scalar(
        select(Chat)
        .where(Chat.tenant_id == context.tenant_id, Chat.direct_key == key)
        .with_for_update()
    )
    if chat is None:
        chat = Chat(
            tenant_id=context.tenant_id,
            kind="direct",
            direct_key=key,
            name=None,
            creator_id=context.user_id,
            version=1,
        )
        session.add(chat)
        await session.flush()
        for uid in ids:
            session.add(
                ChatMember(
                    tenant_id=context.tenant_id,
                    chat_id=chat.id,
                    user_id=uid,
                    name=names[uid],
                    role="member",
                )
            )
        event(session, context, chat, "chat.created")
        await record_audit(session, context, chat.id, "messenger.direct_created")
    else:
        member = await session.get(ChatMember, (context.tenant_id, chat.id, context.user_id))
        if member is None or not member.is_active:
            raise HTTPException(404, detail="Беседа недоступна.")
        member.is_archived = False
    await session.commit()
    await session.refresh(chat)
    return chat


async def create_group(session: AsyncSession, context: TenantContext, data: GroupCreate) -> Chat:
    return await _create_named_chat(session, context, data, kind="group")


async def create_channel(
    session: AsyncSession, context: TenantContext, data: ChannelCreate
) -> Chat:
    return await _create_named_chat(session, context, data, kind="channel")


async def _create_named_chat(
    session: AsyncSession, context: TenantContext, data: GroupCreate, *, kind: str
) -> Chat:
    if context.user_id in data.member_ids:
        raise HTTPException(422, detail="Вы уже добавлены как владелец.")
    ids = [context.user_id, *data.member_ids]
    names = await directory.get_active_user_names(context.tenant_id, ids)
    if set(names) != set(ids):
        raise HTTPException(422, detail="Один из сотрудников недоступен в организации.")
    chat = Chat(
        tenant_id=context.tenant_id,
        kind=kind,
        direct_key=None,
        name=data.name,
        creator_id=context.user_id,
        version=1,
    )
    session.add(chat)
    await session.flush()
    for uid in ids:
        session.add(
            ChatMember(
                tenant_id=context.tenant_id,
                chat_id=chat.id,
                user_id=uid,
                name=names[uid],
                role="owner" if uid == context.user_id else "member",
            )
        )
    event(session, context, chat, "channel.created" if kind == "channel" else "chat.created")
    await record_audit(
        session,
        context,
        chat.id,
        "messenger.channel_created" if kind == "channel" else "messenger.group_created",
    )
    await session.commit()
    await session.refresh(chat)
    return chat


async def rename(
    session: AsyncSession, context: TenantContext, chat_id: UUID, name: str, version: int
) -> None:
    chat, member = await require_chat(session, context, chat_id, lock=True)
    require_owner(chat, member)
    if chat.version != version:
        raise HTTPException(409, detail="Данные уже изменены. Обновите их перед сохранением.")
    if chat.name != name:
        chat.name = name
        chat.version += 1
        event(session, context, chat, "chat.renamed", {"name": name})
        await record_audit(session, context, chat_id, "messenger.renamed")
    await session.commit()


async def add_member(
    session: AsyncSession, context: TenantContext, chat_id: UUID, user_id: UUID
) -> None:
    chat, actor = await require_chat(session, context, chat_id, lock=True)
    require_owner(chat, actor)
    members = await active_members(session, context.tenant_id, chat_id)
    if any(row.user_id == user_id for row in members):
        return
    if len(members) >= 50:
        raise HTTPException(409, detail="В беседе может быть не более 50 участников.")
    names = await directory.get_active_user_names(context.tenant_id, [user_id])
    if user_id not in names:
        raise HTTPException(422, detail="Сотрудник недоступен в организации.")
    member = await session.get(ChatMember, (context.tenant_id, chat_id, user_id))
    if member is None:
        session.add(
            ChatMember(
                tenant_id=context.tenant_id,
                chat_id=chat_id,
                user_id=user_id,
                name=names[user_id],
                role="member",
            )
        )
    else:
        member.is_active = True
        member.is_archived = False
        member.role = "member"
        member.left_at = None
        member.name = names[user_id]
        member.joined_at = datetime.now(UTC)
    chat.version += 1
    event(session, context, chat, "chat.member_added", {"name": names[user_id]})
    await record_audit(session, context, chat_id, "messenger.member_added", user_id)
    await session.commit()


async def remove_member(
    session: AsyncSession, context: TenantContext, chat_id: UUID, user_id: UUID
) -> None:
    chat, actor = await require_chat(session, context, chat_id, lock=True)
    require_owner(chat, actor)
    if user_id == context.user_id:
        raise HTTPException(422, detail="Для выхода используйте отдельное действие.")
    member = await session.get(ChatMember, (context.tenant_id, chat_id, user_id))
    if member is None or not member.is_active:
        raise HTTPException(404, detail="Участник не найден.")
    if member.role == "owner":
        raise HTTPException(409, detail="Нельзя исключить владельца группы.")
    member.is_active = False
    member.left_at = datetime.now(UTC)
    chat.version += 1
    event(session, context, chat, "chat.member_removed", {"name": member.name})
    await record_audit(session, context, chat_id, "messenger.member_removed", user_id)
    await session.commit()


async def transfer_owner(
    session: AsyncSession, context: TenantContext, chat_id: UUID, user_id: UUID
) -> None:
    chat, actor = await require_chat(session, context, chat_id, lock=True)
    require_owner(chat, actor)
    if user_id == context.user_id:
        return
    target = await session.get(ChatMember, (context.tenant_id, chat_id, user_id))
    if (
        target is None
        or not target.is_active
        or not await directory.get_active_user_names(context.tenant_id, [user_id])
    ):
        raise HTTPException(422, detail="Выберите активного участника группы.")
    actor.role = "member"
    target.role = "owner"
    chat.version += 1
    event(session, context, chat, "chat.owner_changed", {"name": target.name})
    await record_audit(session, context, chat_id, "messenger.owner_changed", user_id)
    await session.commit()


async def leave(session: AsyncSession, context: TenantContext, chat_id: UUID) -> None:
    chat, member = await require_chat(session, context, chat_id, lock=True)
    if chat.kind not in {"group", "channel"}:
        raise HTTPException(422, detail="Личный чат можно скрыть из списка.")
    if (
        member.role == "owner"
        and len(await active_members(session, context.tenant_id, chat_id)) > 1
    ):
        raise HTTPException(409, detail="Перед выходом передайте владение другому участнику.")
    member.is_active = False
    member.left_at = datetime.now(UTC)
    chat.version += 1
    event(session, context, chat, "chat.member_left", {"name": member.name})
    await record_audit(session, context, chat_id, "messenger.member_left")
    await session.commit()


async def archive(
    session: AsyncSession, context: TenantContext, chat_id: UUID, archived: bool
) -> None:
    _, member = await require_chat(session, context, chat_id, lock=True)
    member.is_archived = archived
    await session.commit()


async def claim_ownership(session: AsyncSession, context: TenantContext, chat_id: UUID) -> None:
    chat, actor = await require_chat(session, context, chat_id, lock=True)
    if chat.kind not in {"group", "channel"}:
        raise HTTPException(422, detail="Личный чат не имеет владельца.")
    if chat.kind == "channel" and actor.role != "editor":
        raise HTTPException(403, detail="Восстановить владение каналом может действующий редактор.")
    roster = await active_members(session, context.tenant_id, chat_id)
    owners = [row for row in roster if row.role == "owner"]
    if await directory.get_active_user_names(context.tenant_id, [row.user_id for row in owners]):
        raise HTTPException(409, detail="У группы есть действующий владелец.")
    for member in owners:
        member.role = "member"
    actor.role = "owner"
    chat.version += 1
    event(session, context, chat, "chat.owner_changed", {"name": actor.name})
    await record_audit(session, context, chat_id, "messenger.owner_recovered", context.user_id)
    await session.commit()


async def set_channel_role(
    session: AsyncSession,
    context: TenantContext,
    chat_id: UUID,
    user_id: UUID,
    role: str,
    version: int,
) -> None:
    chat, actor = await require_chat(session, context, chat_id, lock=True)
    require_owner(chat, actor)
    if chat.kind != "channel":
        raise HTTPException(422, detail="Роли редактора и подписчика доступны только в канале.")
    if chat.version != version:
        raise HTTPException(409, detail="Состав канала уже изменён. Обновите его.")
    if role not in {"editor", "member"}:
        raise HTTPException(422, detail="Неизвестная роль участника канала.")
    target = await session.get(ChatMember, (context.tenant_id, chat_id, user_id))
    if target is None or not target.is_active:
        raise HTTPException(404, detail="Участник не найден.")
    if target.role == "owner":
        raise HTTPException(409, detail="Для смены владельца используйте передачу владения.")
    if role == "editor" and not await directory.get_active_user_names(context.tenant_id, [user_id]):
        raise HTTPException(
            422, detail="Назначить редактором можно только действующего сотрудника."
        )
    if target.role != role:
        target.role = role
        chat.version += 1
        event(session, context, chat, "channel.role_changed", {"name": target.name, "role": role})
        await record_audit(session, context, chat_id, "messenger.channel_role_changed", user_id)
    await session.commit()
