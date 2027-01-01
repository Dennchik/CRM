"""Закрытые каналы и роль редактора без изменения прежней переписки."""

from alembic import op

revision: str = "messenger_0002"
down_revision: str | None = "messenger_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint(op.f("ck_messenger_chats_chat_shape"), "messenger_chats", type_="check")
    op.create_check_constraint(
        op.f("ck_messenger_chats_chat_shape"),
        "messenger_chats",
        "(kind='direct' AND direct_key IS NOT NULL AND name IS NULL) OR "
        "(kind IN ('group','channel') AND direct_key IS NULL AND name IS NOT NULL)",
    )
    op.drop_constraint(
        op.f("ck_messenger_chat_members_member_role"), "messenger_chat_members", type_="check"
    )
    op.create_check_constraint(
        op.f("ck_messenger_chat_members_member_role"),
        "messenger_chat_members",
        "role IN ('owner','editor','member')",
    )


def downgrade() -> None:
    op.execute("""
    DO $$ BEGIN
      IF EXISTS (SELECT 1 FROM messenger_chats WHERE kind='channel')
        OR EXISTS (SELECT 1 FROM messenger_chat_members WHERE role='editor') THEN
        RAISE EXCEPTION 'Нельзя откатить схему с каналами или редакторами';
      END IF;
    END $$;
    """)
    op.drop_constraint(
        op.f("ck_messenger_chat_members_member_role"), "messenger_chat_members", type_="check"
    )
    op.create_check_constraint(
        op.f("ck_messenger_chat_members_member_role"),
        "messenger_chat_members",
        "role IN ('owner','member')",
    )
    op.drop_constraint(op.f("ck_messenger_chats_chat_shape"), "messenger_chats", type_="check")
    op.create_check_constraint(
        op.f("ck_messenger_chats_chat_shape"),
        "messenger_chats",
        "(kind='direct' AND direct_key IS NOT NULL AND name IS NULL) OR "
        "(kind='group' AND direct_key IS NULL AND name IS NOT NULL)",
    )
