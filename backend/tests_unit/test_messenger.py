"""Изоляция бесед, смена состава, повторные команды и ограниченная общая страница."""

import importlib.util
from datetime import UTC, datetime
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy.dialects import postgresql

from app.api.v1.endpoints import workspace_discussions
from app.core.tenant import TenantContext
from app.modules.messenger import access, inbox, service, timeline
from app.modules.messenger.models import Chat, ChatEntry, ChatMember
from app.modules.messenger.schemas import GroupCreate
from app.platform_core.workspace.contracts import (
    DiscussionMessageCreate,
    WorkspaceDiscussion,
)
from app.platform_core.workspace.pagination import after_cursor, decode_cursor, encode_cursor


@pytest.fixture
def state(monkeypatch):
    context = TenantContext(uuid4(), uuid4(), "admin", "Автор")
    chat = Chat(id=uuid4(), tenant_id=context.tenant_id, kind="group", name="Группа", version=1)
    actor = ChatMember(
        tenant_id=context.tenant_id,
        chat_id=chat.id,
        user_id=context.user_id,
        name="Автор",
        role="owner",
        is_active=True,
        is_archived=False,
        read_position=0,
    )
    peer = ChatMember(
        tenant_id=context.tenant_id,
        chat_id=chat.id,
        user_id=uuid4(),
        name="Участник",
        role="member",
        is_active=True,
        is_archived=False,
        read_position=0,
    )
    session = SimpleNamespace(
        scalar=AsyncMock(),
        scalars=AsyncMock(),
        execute=AsyncMock(),
        get=AsyncMock(),
        add=Mock(),
        commit=AsyncMock(),
        flush=AsyncMock(),
        refresh=AsyncMock(),
    )
    monkeypatch.setattr(service, "require_chat", AsyncMock(return_value=(chat, actor)))
    monkeypatch.setattr(service, "active_members", AsyncMock(return_value=[actor, peer]))
    monkeypatch.setattr(service, "record_audit", AsyncMock())
    monkeypatch.setattr(
        service.directory,
        "get_active_user_names",
        AsyncMock(return_value={peer.user_id: peer.name}),
    )
    return SimpleNamespace(context=context, chat=chat, actor=actor, peer=peer, session=session)


@pytest.mark.parametrize(
    "payload",
    [
        {"name": " ", "member_ids": [str(uuid4())]},
        {"name": "Группа", "member_ids": []},
        {"name": "Группа", "member_ids": [str(uuid4())], "tenant_id": str(uuid4())},
        {"name": "Группа", "member_ids": [str(uuid4()) for _ in range(50)]},
    ],
)
def test_group_rejects_empty_overflow_and_forged_context(payload):
    with pytest.raises(ValidationError):
        GroupCreate.model_validate(payload)


def test_group_rejects_duplicate_members():
    uid = uuid4()
    with pytest.raises(ValidationError):
        GroupCreate(name="Группа", member_ids=[uid, uid])


async def test_administrator_cannot_read_chat_without_membership(state):
    result = Mock()
    result.one_or_none.return_value = None
    state.session.execute.return_value = result
    with pytest.raises(HTTPException) as error:
        await access.require_chat(state.session, state.context, state.chat.id)
    assert error.value.status_code == 404
    sql = str(state.session.execute.call_args.args[0].compile(dialect=postgresql.dialect()))
    assert "messenger_chat_members.is_active IS true" in sql
    assert "messenger_chat_members.user_id" in sql and "messenger_chats.tenant_id" in sql


async def test_membership_is_rechecked_after_waiting_for_chat_lock(state):
    state.session.scalar.side_effect = [state.context.user_id, state.chat, None]
    with pytest.raises(HTTPException) as error:
        await access.require_chat(state.session, state.context, state.chat.id, lock=True)
    assert error.value.status_code == 404
    assert state.session.scalar.await_count == 3
    query = state.session.scalar.call_args.args[0]
    assert query.get_execution_options()["populate_existing"] is True
    assert "FOR UPDATE" in str(query.compile(dialect=postgresql.dialect()))


async def test_direct_is_canonical_and_reopens_only_current_membership(state):
    names = {state.context.user_id: "Автор", state.peer.user_id: "Участник"}
    service.directory.get_active_user_names.return_value = names
    state.session.scalar.return_value = state.chat
    state.session.get.return_value = state.actor
    state.actor.is_archived = True
    await service.direct(state.session, state.context, state.peer.user_id)
    params = state.session.execute.call_args.args[1]
    assert params["key"].endswith(":".join(sorted(map(str, names))))
    assert not state.actor.is_archived
    state.session.add.assert_not_called()
    state.session.commit.assert_awaited_once()


async def test_direct_rejects_self_and_inactive_peer(state):
    with pytest.raises(HTTPException):
        await service.direct(state.session, state.context, state.context.user_id)
    service.directory.get_active_user_names.return_value = {state.context.user_id: "Автор"}
    with pytest.raises(HTTPException):
        await service.direct(state.session, state.context, state.peer.user_id)
    state.session.execute.assert_not_awaited()


async def test_group_requires_all_core_members_before_writing(state):
    service.directory.get_active_user_names.return_value = {state.context.user_id: "Автор"}
    with pytest.raises(HTTPException):
        await service.create_group(
            state.session,
            state.context,
            GroupCreate(name="Группа", member_ids=[state.peer.user_id]),
        )
    state.session.add.assert_not_called()


async def test_only_owner_can_manage_members(state):
    state.actor.role = "member"
    with pytest.raises(HTTPException) as error:
        await service.add_member(state.session, state.context, state.chat.id, uuid4())
    assert error.value.status_code == 403
    state.session.commit.assert_not_awaited()


async def test_removed_member_loses_access_without_deleting_history(state):
    state.session.get.return_value = state.peer
    await service.remove_member(state.session, state.context, state.chat.id, state.peer.user_id)
    assert not state.peer.is_active and state.peer.left_at
    assert state.chat.version == 2
    entry = state.session.add.call_args.args[0]
    assert entry.event_code == "chat.member_removed"
    state.session.commit.assert_awaited_once()


async def test_owner_must_transfer_before_leaving_other_members(state):
    with pytest.raises(HTTPException) as error:
        await service.leave(state.session, state.context, state.chat.id)
    assert error.value.status_code == 409 and state.actor.is_active
    state.session.commit.assert_not_awaited()


async def test_transfer_changes_roles_and_writes_event_in_one_commit(state):
    state.session.get.return_value = state.peer
    await service.transfer_owner(state.session, state.context, state.chat.id, state.peer.user_id)
    assert state.actor.role == "member" and state.peer.role == "owner"
    assert state.session.add.call_args.args[0].event_code == "chat.owner_changed"
    state.session.commit.assert_awaited_once()


async def test_existing_owner_prevents_recovery(state):
    with pytest.raises(HTTPException) as error:
        await service.claim_ownership(state.session, state.context, state.chat.id)
    assert error.value.status_code == 409
    state.session.commit.assert_not_awaited()


async def test_active_chat_member_can_recover_inactive_owner(state):
    state.actor.role = "member"
    state.peer.role = "owner"
    service.directory.get_active_user_names.return_value = {}
    await service.claim_ownership(state.session, state.context, state.chat.id)
    assert state.actor.role == "owner" and state.peer.role == "member"
    state.session.commit.assert_awaited_once()


async def test_message_retry_is_idempotent_and_rejects_reuse(state, monkeypatch):
    monkeypatch.setattr(access, "require_chat", AsyncMock(return_value=(state.chat, state.actor)))
    message = DiscussionMessageCreate(client_message_id=uuid4(), body="Сообщение")
    existing = ChatEntry(body=message.body, mentions=[])
    state.session.scalar.return_value = existing
    assert (
        await timeline.send_message(state.session, state.context, state.chat.id, message)
        is existing
    )
    state.session.add.assert_not_called()
    state.session.commit.assert_not_awaited()
    message.body = "Другой текст"
    with pytest.raises(HTTPException) as error:
        await timeline.send_message(state.session, state.context, state.chat.id, message)
    assert error.value.status_code == 409


async def test_message_cannot_mention_outsider_or_self(state, monkeypatch):
    monkeypatch.setattr(access, "require_chat", AsyncMock(return_value=(state.chat, state.actor)))
    monkeypatch.setattr(access, "active_members", AsyncMock(return_value=[state.actor, state.peer]))
    state.session.scalar.return_value = None
    for uid in (uuid4(), state.context.user_id):
        with pytest.raises(HTTPException):
            await timeline.send_message(
                state.session,
                state.context,
                state.chat.id,
                DiscussionMessageCreate(client_message_id=uuid4(), body="Текст", mention_ids=[uid]),
            )
    state.session.add.assert_not_called()


async def test_message_and_unhide_share_commit_and_audit_has_no_content(state, monkeypatch):
    monkeypatch.setattr(access, "require_chat", AsyncMock(return_value=(state.chat, state.actor)))
    monkeypatch.setattr(access, "active_members", AsyncMock(return_value=[state.actor, state.peer]))
    state.session.scalar.return_value = None
    data = DiscussionMessageCreate(
        client_message_id=uuid4(), body="Закрытая переписка", mention_ids=[state.peer.user_id]
    )
    entry = await timeline.send_message(state.session, state.context, state.chat.id, data)
    assert entry.mentions == [{"user_id": str(state.peer.user_id), "name": state.peer.name}]
    assert "is_archived" in str(state.session.execute.call_args.args[0])
    assert data.body not in str(service.record_audit.call_args)
    state.session.commit.assert_awaited_once()


async def test_read_position_must_belong_to_chat_and_never_decreases(state, monkeypatch):
    monkeypatch.setattr(access, "require_chat", AsyncMock(return_value=(state.chat, state.actor)))
    monkeypatch.setattr(timeline, "counts", AsyncMock(return_value={}))
    state.actor.read_position = 10
    state.session.scalar.return_value = None
    with pytest.raises(HTTPException):
        await timeline.mark_read(state.session, state.context, state.chat.id, 50)
    state.session.scalar.return_value = 4
    await timeline.mark_read(state.session, state.context, state.chat.id, 4)
    assert state.actor.read_position == 10


def test_personal_list_filters_membership_before_search_counts_and_pagination(state):
    query = inbox.statement(state.context, "Поиск", "mentions")
    compiled = query.compile(dialect=postgresql.dialect())
    sql = str(compiled)
    assert "messenger_chat_members.is_active IS true" in sql
    assert "messenger_chat_members.is_archived IS false" in sql
    assert "messenger_chat_entries.mentions @>" in sql
    assert state.context.tenant_id in compiled.params.values()
    assert state.context.user_id in compiled.params.values()


def test_cursor_roundtrip_and_equal_date_order():
    row = WorkspaceDiscussion(
        product_code="messenger",
        kind="group",
        id=uuid4(),
        title="Чат",
        updated_at=datetime.now(UTC),
    )
    cursor = decode_cursor(encode_cursor(row))
    assert cursor and cursor.id == row.id
    query = after_cursor(Chat.updated_at, Chat.kind, Chat.id, "messenger", cursor)
    sql = str(query.compile(dialect=postgresql.dialect()))
    assert "updated_at <" in sql and "kind >" in sql and "id >" in sql
    with pytest.raises(HTTPException):
        decode_cursor("не позиция")


async def test_combined_list_skips_disabled_product_and_limits_public_provider(monkeypatch, state):
    monkeypatch.setattr(
        workspace_discussions,
        "get_product_access",
        AsyncMock(
            side_effect=[
                SimpleNamespace(available=False, permissions=[]),
                SimpleNamespace(available=True, permissions=["messenger.view"]),
            ]
        ),
    )
    task_provider = AsyncMock()
    chat_provider = AsyncMock(return_value=([], 0))
    monkeypatch.setattr(workspace_discussions, "tasks_page", task_provider)
    monkeypatch.setattr(workspace_discussions, "messenger_page", chat_provider)
    result = await workspace_discussions.list_discussions(
        state.context, state.session, 10, None, "all", None
    )
    assert result.items == [] and result.total == 0
    task_provider.assert_not_awaited()
    assert chat_provider.call_args.args[2] == 11


def test_migration_creates_only_messenger_tables_offline():
    path = Path(__file__).parents[1] / "migrations_tenant/versions/0009_messenger_product.py"
    spec = importlib.util.spec_from_file_location("messenger_migration", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    output = StringIO()
    context = MigrationContext.configure(
        dialect_name="postgresql", opts={"as_sql": True, "output_buffer": output}
    )
    with Operations.context(context):
        module.upgrade()
    sql = output.getvalue()
    assert sql.count("CREATE TABLE") == 3
    assert "uq_messenger_direct_pair" in sql and "GENERATED BY DEFAULT AS IDENTITY" in sql
    assert "product_tasks" not in sql and module.down_revision == "tenant_0001"


@pytest.mark.parametrize("role,allowed", [("owner", True), ("editor", True), ("member", False)])
async def test_channel_publishing_depends_on_chat_role(state, role, allowed):
    state.chat.kind = "channel"
    state.actor.role = role
    assert await access.can_send(state.context, state.chat, [state.actor, state.peer]) is allowed


async def test_channel_subscriber_cannot_send_or_retry_previous_publication(state, monkeypatch):
    state.chat.kind = "channel"
    state.actor.role = "member"
    monkeypatch.setattr(access, "require_chat", AsyncMock(return_value=(state.chat, state.actor)))
    with pytest.raises(HTTPException) as error:
        await timeline.send_message(
            state.session,
            state.context,
            state.chat.id,
            DiscussionMessageCreate(client_message_id=uuid4(), body="Публикация"),
        )
    assert error.value.status_code == 403
    state.session.scalar.assert_not_awaited()
    state.session.commit.assert_not_awaited()


async def test_channel_editor_does_not_manage_membership(state):
    state.chat.kind = "channel"
    state.actor.role = "editor"
    with pytest.raises(HTTPException) as error:
        await service.add_member(state.session, state.context, state.chat.id, uuid4())
    assert error.value.status_code == 403


async def test_channel_role_change_is_versioned_and_records_event(state):
    state.chat.kind = "channel"
    state.session.get.return_value = state.peer
    await service.set_channel_role(
        state.session, state.context, state.chat.id, state.peer.user_id, "editor", 1
    )
    assert state.peer.role == "editor" and state.chat.version == 2
    assert state.session.add.call_args.args[0].event_code == "channel.role_changed"
    state.session.commit.assert_awaited_once()


async def test_channel_stale_role_change_and_owner_demotion_are_rejected(state):
    state.chat.kind = "channel"
    state.session.get.return_value = state.actor
    with pytest.raises(HTTPException) as error:
        await service.set_channel_role(
            state.session, state.context, state.chat.id, state.context.user_id, "member", 1
        )
    assert error.value.status_code == 409
    with pytest.raises(HTTPException):
        await service.set_channel_role(
            state.session, state.context, state.chat.id, state.peer.user_id, "editor", 2
        )
    state.session.commit.assert_not_awaited()


async def test_group_cannot_receive_channel_editor_role(state):
    with pytest.raises(HTTPException) as error:
        await service.set_channel_role(
            state.session, state.context, state.chat.id, state.peer.user_id, "editor", 1
        )
    assert error.value.status_code == 422


async def test_inactive_employee_cannot_be_promoted_to_editor(state):
    state.chat.kind = "channel"
    state.session.get.return_value = state.peer
    service.directory.get_active_user_names.return_value = {}
    with pytest.raises(HTTPException) as error:
        await service.set_channel_role(
            state.session, state.context, state.chat.id, state.peer.user_id, "editor", 1
        )
    assert error.value.status_code == 422 and state.peer.role == "member"


async def test_only_editor_can_recover_channel_ownership(state):
    state.chat.kind = "channel"
    state.actor.role = "member"
    state.peer.role = "owner"
    service.directory.get_active_user_names.return_value = {}
    with pytest.raises(HTTPException) as error:
        await service.claim_ownership(state.session, state.context, state.chat.id)
    assert error.value.status_code == 403
    state.actor.role = "editor"
    await service.claim_ownership(state.session, state.context, state.chat.id)
    assert state.actor.role == "owner" and state.peer.role == "member"


def test_channel_can_start_with_only_owner_but_group_cannot():
    from app.modules.messenger.schemas import ChannelCreate, ChannelRoleInput

    assert ChannelCreate(name="Объявления").member_ids == []
    with pytest.raises(ValidationError):
        GroupCreate(name="Группа", member_ids=[])
    with pytest.raises(ValidationError):
        ChannelRoleInput(user_id=uuid4(), role="owner", version=1)
    with pytest.raises(ValidationError):
        ChannelRoleInput(user_id=uuid4(), role="editor", version=True)


def test_channel_and_chat_lists_are_separated_before_pagination(state):
    chat_sql = inbox.statement(state.context, None, "all").compile(dialect=postgresql.dialect())
    channel_sql = inbox.statement(state.context, None, "all", kind="channel").compile(
        dialect=postgresql.dialect()
    )
    assert any(value == ["direct", "group"] for value in chat_sql.params.values())
    assert "channel" in channel_sql.params.values()
    assert "messenger_chat_members.is_active IS true" in str(channel_sql)


def test_channel_migration_preserves_rows_and_blocks_destructive_downgrade():
    path = Path(__file__).parents[1] / "migrations_tenant/versions/0010_messenger_channels.py"
    spec = importlib.util.spec_from_file_location("channel_migration", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    output = StringIO()
    context = MigrationContext.configure(
        dialect_name="postgresql", opts={"as_sql": True, "output_buffer": output}
    )
    with Operations.context(context):
        module.upgrade()
    sql = output.getvalue()
    assert "channel" in sql and "editor" in sql
    assert all(
        value not in sql for value in ("DELETE FROM", "DROP TABLE", "UPDATE ", "CREATE TABLE")
    )
    output = StringIO()
    context = MigrationContext.configure(
        dialect_name="postgresql", opts={"as_sql": True, "output_buffer": output}
    )
    with Operations.context(context):
        module.downgrade()
    assert "RAISE EXCEPTION" in output.getvalue()


async def test_publication_refusal_uses_common_error_envelope(state, monkeypatch):
    import httpx
    from fastapi import FastAPI

    from app.api.errors import register_error_handlers

    app = FastAPI()
    register_error_handlers(app)
    state.chat.kind = "channel"
    state.actor.role = "member"
    monkeypatch.setattr(access, "require_chat", AsyncMock(return_value=(state.chat, state.actor)))

    @app.post("/publication")
    async def publish() -> None:
        await timeline.send_message(
            state.session,
            state.context,
            state.chat.id,
            DiscussionMessageCreate(client_message_id=uuid4(), body="Не публиковать"),
        )

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://local"
    ) as client:
        response = await client.post("/publication")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "channel_publication_forbidden"
    assert "detail" not in response.json()
