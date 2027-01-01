"""Личный список: строки других бесед не участвуют ни в данных, ни в счётчиках."""

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import Select, func, select
from sqlalchemy.engine import Row
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenant import TenantContext
from app.modules.messenger import access, timeline
from app.modules.messenger.models import Chat
from app.modules.messenger.models import ChatEntry as Entry
from app.modules.messenger.models import ChatMember as Member
from app.modules.messenger.schemas import ChatResponse
from app.platform_core.authorization.permissions import has_permission
from app.platform_core.identity import directory
from app.platform_core.workspace.contracts import DiscussionAttention, DiscussionPreview


def statement(
    context: TenantContext,
    search: str | None,
    mode: str,
    include_archived: bool = False,
    kind: str = "chats",
) -> Select[Chat, Member, str]:
    partner = Member.__table__.alias("partner")
    other_name = (
        select(partner.c.name)
        .where(
            partner.c.tenant_id == Chat.tenant_id,
            partner.c.chat_id == Chat.id,
            partner.c.user_id != context.user_id,
            partner.c.is_active.is_(True),
        )
        .order_by(partner.c.user_id)
        .limit(1)
        .correlate(Chat)
        .scalar_subquery()
    )
    title = func.coalesce(Chat.name, other_name, "Сотрудник").label("title")
    query = (
        select(Chat, Member, title)
        .join(Member, (Member.tenant_id == Chat.tenant_id) & (Member.chat_id == Chat.id))
        .where(
            Chat.tenant_id == context.tenant_id,
            Member.user_id == context.user_id,
            Member.is_active.is_(True),
        )
    )
    if kind == "chats":
        query = query.where(Chat.kind.in_(("direct", "group")))
    elif kind == "channel":
        query = query.where(Chat.kind == "channel")
    if not include_archived:
        query = query.where(Member.is_archived.is_(False))
    if search:
        query = query.where(title.ilike(f"%{search}%"))
    if mode in {"unread", "mentions"}:
        unread = select(Entry.id).where(
            Entry.tenant_id == context.tenant_id,
            Entry.chat_id == Chat.id,
            Entry.author_id != context.user_id,
            Entry.position > Member.read_position,
        )
        if mode == "mentions":
            unread = unread.where(Entry.mentions.contains([{"user_id": str(context.user_id)}]))
        query = query.where(unread.exists())
    return query


async def hydrate(
    session: AsyncSession, context: TenantContext, rows: Sequence[Row[Chat, Member, str]]
) -> list[ChatResponse]:
    if not rows:
        return []
    ids = [row[0].id for row in rows]
    roster = list(
        await session.scalars(
            select(Member).where(
                Member.tenant_id == context.tenant_id,
                Member.chat_id.in_(ids),
                Member.is_active.is_(True),
            )
        )
    )
    names = await directory.get_active_user_names(
        context.tenant_id, [row.user_id for row in roster]
    )
    previews = await session.scalars(
        select(Entry)
        .where(Entry.tenant_id == context.tenant_id, Entry.chat_id.in_(ids))
        .distinct(Entry.chat_id)
        .order_by(Entry.chat_id, Entry.position.desc())
    )
    last = {
        row.chat_id: DiscussionPreview(
            kind=row.kind,
            author_name=row.author_name,
            body=row.body[:180] if row.body else None,
            event_code=row.event_code,
            event_data=row.event_data,
            created_at=row.created_at,
        )
        for row in previews
    }
    counts = await timeline.counts(session, context, ids)
    result = []
    for chat, member, title in rows:
        members = [row for row in roster if row.chat_id == chat.id]
        peer = next((row for row in members if row.user_id != context.user_id), None)
        if chat.kind == "direct" and peer:
            title = names.get(peer.user_id, peer.name)
        value = counts.get(chat.id, DiscussionAttention())
        result.append(
            ChatResponse(
                id=chat.id,
                kind=chat.kind,
                title=title,
                version=chat.version,
                updated_at=chat.updated_at,
                is_archived=member.is_archived,
                can_manage=chat.kind in {"group", "channel"}
                and member.role == "owner"
                and has_permission(context.role_code, "messenger.send"),
                can_send=has_permission(context.role_code, "messenger.send")
                and (
                    chat.kind == "group"
                    or (chat.kind == "channel" and member.role in {"owner", "editor"})
                    or (chat.kind == "direct" and peer is not None and peer.user_id in names)
                ),
                can_claim_ownership=(
                    chat.kind == "group" or (chat.kind == "channel" and member.role == "editor")
                )
                and member.role != "owner"
                and not any(row.role == "owner" and row.user_id in names for row in members)
                and has_permission(context.role_code, "messenger.send"),
                member_count=len(members),
                last_entry=last.get(chat.id),
                unread_count=value.unread_count,
                mention_count=value.mention_count,
            )
        )
    return result


async def get_chat(session: AsyncSession, context: TenantContext, chat_id: UUID) -> ChatResponse:
    await access.require_chat(session, context, chat_id)
    rows = (
        await session.execute(
            statement(context, None, "all", True, "all").where(Chat.id == chat_id)
        )
    ).all()
    return (await hydrate(session, context, list(rows)))[0]


async def list_chats(
    session: AsyncSession,
    context: TenantContext,
    limit: int,
    offset: int,
    search: str | None,
    mode: str,
    include_archived: bool = False,
    kind: str = "chats",
) -> tuple[list[ChatResponse], int]:
    query = statement(context, search, mode, include_archived, kind)
    total = int(await session.scalar(select(func.count()).select_from(query.subquery())) or 0)
    rows = (
        await session.execute(
            query.order_by(Chat.updated_at.desc(), Chat.kind, Chat.id).limit(limit).offset(offset)
        )
    ).all()
    return await hydrate(session, context, list(rows)), total
