"""Сообщения и прочтение доступны только текущему участнику беседы."""

from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenant import TenantContext
from app.modules.messenger import access
from app.modules.messenger.models import ChatEntry as Entry
from app.modules.messenger.models import ChatMember as Member
from app.modules.messenger.schemas import ChatEntryResponse, ChatTimelineResponse, MemberResponse
from app.modules.messenger.service import record_audit
from app.platform_core.authorization.permissions import has_permission
from app.platform_core.identity import directory
from app.platform_core.workspace.contracts import DiscussionAttention, DiscussionMessageCreate


async def counts(
    session: AsyncSession, context: TenantContext, ids: list[UUID]
) -> dict[UUID, DiscussionAttention]:
    if not ids:
        return {}
    rows = await session.execute(
        select(
            Member.chat_id,
            Member.read_position,
            func.count(Entry.id),
            func.count(Entry.id).filter(
                Entry.mentions.contains([{"user_id": str(context.user_id)}])
            ),
        )
        .outerjoin(
            Entry,
            (Entry.tenant_id == Member.tenant_id)
            & (Entry.chat_id == Member.chat_id)
            & (Entry.position > Member.read_position)
            & (Entry.author_id != context.user_id),
        )
        .where(
            Member.tenant_id == context.tenant_id,
            Member.user_id == context.user_id,
            Member.is_active.is_(True),
            Member.chat_id.in_(ids),
        )
        .group_by(Member.chat_id, Member.read_position)
    )
    return {
        cid: DiscussionAttention(
            read_position=position, unread_count=unread, mention_count=mentions
        )
        for cid, position, unread, mentions in rows
    }


async def members(
    session: AsyncSession, context: TenantContext, chat_id: UUID
) -> list[MemberResponse]:
    await access.require_chat(session, context, chat_id)
    rows = await access.active_members(session, context.tenant_id, chat_id)
    names = await directory.get_active_user_names(context.tenant_id, [row.user_id for row in rows])
    return [
        MemberResponse(
            user_id=row.user_id,
            full_name=names.get(row.user_id, row.name),
            role=row.role,
            can_mention=row.user_id in names and row.user_id != context.user_id,
        )
        for row in rows
    ]


async def list_entries(
    session: AsyncSession,
    context: TenantContext,
    chat_id: UUID,
    *,
    before: int | None = None,
    after: int | None = None,
    limit: int = 50,
) -> ChatTimelineResponse:
    if before is not None and after is not None:
        raise HTTPException(422, detail="Выберите одно направление чтения ленты.")
    chat, _ = await access.require_chat(session, context, chat_id)
    query = select(Entry).where(Entry.tenant_id == context.tenant_id, Entry.chat_id == chat_id)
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
    can_send = has_permission(context.role_code, "messenger.send") and await access.can_send(
        context, chat, await access.active_members(session, context.tenant_id, chat_id)
    )
    return ChatTimelineResponse(
        items=[ChatEntryResponse.model_validate(row) for row in rows],
        has_more=has_more,
        can_send=can_send,
        attention=(await counts(session, context, [chat_id])).get(chat_id, DiscussionAttention()),
    )


async def send_message(
    session: AsyncSession, context: TenantContext, chat_id: UUID, data: DiscussionMessageCreate
) -> Entry:
    chat, member = await access.require_chat(session, context, chat_id, lock=True)
    if chat.kind == "channel" and member.role not in {"owner", "editor"}:
        raise HTTPException(
            403,
            detail={
                "code": "channel_publication_forbidden",
                "message": "Публиковать в канале могут владелец и редакторы.",
            },
        )
    existing = await session.scalar(
        select(Entry).where(
            Entry.tenant_id == context.tenant_id,
            Entry.chat_id == chat_id,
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
    roster = await access.active_members(session, context.tenant_id, chat_id)
    if not await access.can_send(context, chat, roster):
        raise HTTPException(409, detail="Собеседник недоступен. История сохранена.")
    selected = set(data.mention_ids)
    if context.user_id in selected or not selected <= {row.user_id for row in roster}:
        raise HTTPException(422, detail="Упоминать можно других активных участников беседы.")
    names = await directory.get_active_user_names(context.tenant_id, selected)
    if selected != set(names):
        raise HTTPException(422, detail="Один из участников недоступен для упоминания.")
    entry = Entry(
        tenant_id=context.tenant_id,
        chat_id=chat_id,
        kind="message",
        body=data.body,
        author_id=context.user_id,
        author_name=context.user_name,
        client_message_id=data.client_message_id,
        event_data={},
        mentions=[{"user_id": str(uid), "name": names[uid]} for uid in data.mention_ids],
    )
    session.add(entry)
    chat.updated_at = func.clock_timestamp()
    await session.flush()
    # Новое сообщение возвращает скрытую беседу в личные списки участников.
    await session.execute(
        update(Member)
        .where(
            Member.tenant_id == context.tenant_id,
            Member.chat_id == chat_id,
            Member.is_active.is_(True),
        )
        .values(is_archived=False)
    )
    await record_audit(session, context, chat_id, "messenger.message_sent")
    await session.commit()
    return entry


async def mark_read(
    session: AsyncSession, context: TenantContext, chat_id: UUID, position: int
) -> DiscussionAttention:
    _, member = await access.require_chat(session, context, chat_id, lock=True)
    found = await session.scalar(
        select(Entry.position).where(
            Entry.tenant_id == context.tenant_id,
            Entry.chat_id == chat_id,
            Entry.position == position,
        )
    )
    if found is None:
        raise HTTPException(422, detail="Запись не принадлежит этой беседе.")
    member.read_position = max(member.read_position, position)
    await session.commit()
    return (await counts(session, context, [chat_id])).get(chat_id, DiscussionAttention())
