"""Перепиской и составом бесед владеет самостоятельный продукт «Мессенджер»."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import TenantBase
from app.db.mixins import TenantEntityMixin


class Chat(TenantEntityMixin, TenantBase):
    __tablename__ = "messenger_chats"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_messenger_chats_tenant_id"),
        UniqueConstraint("tenant_id", "direct_key", name="uq_messenger_direct_pair"),
        CheckConstraint(
            "(kind='direct' AND direct_key IS NOT NULL AND name IS NULL) OR "
            "(kind IN ('group','channel') AND direct_key IS NULL AND name IS NOT NULL)",
            name="chat_shape",
        ),
        CheckConstraint("version>0", name="version_positive"),
        Index("ix_messenger_chats_tenant_updated", "tenant_id", "updated_at"),
    )
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    direct_key: Mapped[str | None] = mapped_column(String(80), nullable=True)
    name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    creator_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")


class ChatMember(TenantBase):
    __tablename__ = "messenger_chat_members"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "chat_id"],
            ["messenger_chats.tenant_id", "messenger_chats.id"],
            ondelete="CASCADE",
        ),
        CheckConstraint("role IN ('owner','editor','member')", name="member_role"),
        CheckConstraint("read_position>=0", name="read_position_nonnegative"),
        Index("ix_messenger_member_inbox", "tenant_id", "user_id", "is_active", "is_archived"),
    )
    tenant_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    chat_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    is_archived: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    read_position: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default="0"
    )
    joined_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.clock_timestamp()
    )
    left_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ChatEntry(TenantEntityMixin, TenantBase):
    __tablename__ = "messenger_chat_entries"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "chat_id"],
            ["messenger_chats.tenant_id", "messenger_chats.id"],
            ondelete="CASCADE",
        ),
        UniqueConstraint(
            "tenant_id",
            "chat_id",
            "author_id",
            "client_message_id",
            name="uq_messenger_client_message",
        ),
        Index("ix_messenger_chat_order", "tenant_id", "chat_id", "position"),
        Index("ix_messenger_mentions", "mentions", postgresql_using="gin"),
        CheckConstraint(
            "(kind='message' AND body IS NOT NULL AND client_message_id IS NOT NULL "
            "AND event_code IS NULL) OR "
            "(kind='event' AND body IS NULL AND client_message_id IS NULL "
            "AND event_code IS NOT NULL)",
            name="entry_shape",
        ),
        CheckConstraint(
            "body IS NULL OR length(trim(body)) BETWEEN 1 AND 4000", name="body_length"
        ),
    )
    chat_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    position: Mapped[int] = mapped_column(BigInteger, Identity(), nullable=False, unique=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.clock_timestamp()
    )
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    author_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    author_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    body: Mapped[str | None] = mapped_column(Text, nullable=True)
    client_message_id: Mapped[UUID | None] = mapped_column(Uuid, nullable=True)
    event_code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    event_data: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    mentions: Mapped[list[dict[str, str]]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )
