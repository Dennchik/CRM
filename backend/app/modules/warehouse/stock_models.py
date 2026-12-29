"""Хранение документов, неизменяемой истории и проекций WMS."""

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import TenantBase
from app.db.mixins import TenantEntityMixin

QUANTITY = Numeric(24, 6)


def reference(column: str, table: str, name: str) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["tenant_id", column], [f"{table}.tenant_id", f"{table}.id"], name=name
    )


class StockUnit(TenantEntityMixin, TenantBase):
    __tablename__ = "warehouse_units"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_wms_unit_id"),
        UniqueConstraint("tenant_id", "label", name="uq_wms_unit_label"),
        CheckConstraint("quantity_scale BETWEEN 0 AND 6", name="scale"),
    )
    label: Mapped[str] = mapped_column(String(24))
    quantity_scale: Mapped[int] = mapped_column(Integer, default=6)


class StockDocument(TenantEntityMixin, TenantBase):
    __tablename__ = "warehouse_documents"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_wms_doc_id"),
        UniqueConstraint("tenant_id", "number", name="uq_wms_doc_number"),
        UniqueConstraint("tenant_id", "reversal_of_id", name="uq_wms_doc_reversal_of_id"),
        reference("warehouse_id", "warehouses", "fk_stock_doc_warehouse"),
        reference("target_warehouse_id", "warehouses", "fk_stock_doc_target"),
        reference("reversal_of_id", "warehouse_documents", "fk_stock_doc_original"),
        CheckConstraint(
            "kind IN ('receipt','issue','transfer','adjustment','reversal')", name="kind"
        ),
        CheckConstraint("status IN ('draft','posted','cancelled','reversed')", name="status"),
        CheckConstraint("version > 0", name="version"),
        CheckConstraint("(kind = 'transfer') = (target_warehouse_id IS NOT NULL)", name="target"),
        CheckConstraint(
            "target_warehouse_id IS NULL OR target_warehouse_id <> warehouse_id", name="different"
        ),
        CheckConstraint("(kind = 'reversal') = (reversal_of_id IS NOT NULL)", name="reversal"),
        Index("ix_stock_documents_tenant_created", "tenant_id", "created_at"),
    )
    number: Mapped[str] = mapped_column(String(40))
    kind: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), default="draft")
    warehouse_id: Mapped[UUID] = mapped_column(Uuid)
    target_warehouse_id: Mapped[UUID | None] = mapped_column(Uuid)
    reversal_of_id: Mapped[UUID | None] = mapped_column(Uuid)
    actor_id: Mapped[UUID] = mapped_column(Uuid)
    document_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    posted_by: Mapped[UUID | None] = mapped_column(Uuid)
    version: Mapped[int] = mapped_column(Integer, default=1)
    comment: Mapped[str] = mapped_column(String(4000), default="")


class StockLine(TenantEntityMixin, TenantBase):
    __tablename__ = "warehouse_document_lines"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_wms_line_id"),
        UniqueConstraint(
            "tenant_id", "document_id", "line_no", name="uq_wms_line_document_id_line_no"
        ),
        UniqueConstraint(
            "tenant_id", "document_id", "product_id", name="uq_wms_line_document_id_product_id"
        ),
        reference("document_id", "warehouse_documents", "fk_stock_line_doc"),
        reference("product_id", "warehouse_products", "fk_stock_line_product"),
        CheckConstraint("quantity >= 0", name="quantity"),
    )
    document_id: Mapped[UUID] = mapped_column(Uuid)
    product_id: Mapped[UUID] = mapped_column(Uuid)
    line_no: Mapped[int] = mapped_column(Integer)
    quantity: Mapped[Decimal] = mapped_column(QUANTITY)
    counted_from: Mapped[Decimal | None] = mapped_column(QUANTITY)
    stock_version: Mapped[int | None] = mapped_column(Integer)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB)


class StockBalance(TenantEntityMixin, TenantBase):
    __tablename__ = "warehouse_stock_balances"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "warehouse_id", "product_id", name="uq_wms_balance_warehouse_id_product_id"
        ),
        reference("warehouse_id", "warehouses", "fk_stock_balance_warehouse"),
        reference("product_id", "warehouse_products", "fk_stock_balance_product"),
        CheckConstraint("on_hand >= reserved AND reserved >= 0", name="available"),
    )
    warehouse_id: Mapped[UUID] = mapped_column(Uuid)
    product_id: Mapped[UUID] = mapped_column(Uuid)
    on_hand: Mapped[Decimal] = mapped_column(QUANTITY, default=0)
    reserved: Mapped[Decimal] = mapped_column(QUANTITY, default=0)
    stock_version: Mapped[int] = mapped_column(Integer, default=0)


class StockMovement(TenantEntityMixin, TenantBase):
    __tablename__ = "warehouse_stock_movements"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_wms_move_id"),
        UniqueConstraint(
            "tenant_id", "document_line_id", "leg", name="uq_wms_move_document_line_id_leg"
        ),
        UniqueConstraint(
            "tenant_id", "reverses_movement_id", name="uq_wms_move_reverses_movement_id"
        ),
        reference("document_line_id", "warehouse_document_lines", "fk_stock_move_line"),
        reference("warehouse_id", "warehouses", "fk_stock_move_warehouse"),
        reference("product_id", "warehouse_products", "fk_stock_move_product"),
        reference("reverses_movement_id", "warehouse_stock_movements", "fk_stock_move_original"),
        CheckConstraint("signed_quantity <> 0", name="nonzero"),
        Index("ix_stock_move_pair", "tenant_id", "warehouse_id", "product_id", "created_at"),
    )
    document_line_id: Mapped[UUID] = mapped_column(Uuid)
    warehouse_id: Mapped[UUID] = mapped_column(Uuid)
    product_id: Mapped[UUID] = mapped_column(Uuid)
    signed_quantity: Mapped[Decimal] = mapped_column(QUANTITY)
    leg: Mapped[int] = mapped_column(Integer)
    reverses_movement_id: Mapped[UUID | None] = mapped_column(Uuid)


class StockReservation(TenantEntityMixin, TenantBase):
    __tablename__ = "warehouse_reservations"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_wms_reserve_id"),
        reference("warehouse_id", "warehouses", "fk_stock_reserve_warehouse"),
        reference("product_id", "warehouse_products", "fk_stock_reserve_product"),
        CheckConstraint(
            "initial > 0 AND consumed >= 0 AND released >= 0 AND remaining >= 0", name="parts"
        ),
        CheckConstraint("initial = consumed + released + remaining", name="total"),
        Index("ix_stock_reserve_pair", "tenant_id", "warehouse_id", "product_id", "remaining"),
    )
    warehouse_id: Mapped[UUID] = mapped_column(Uuid)
    product_id: Mapped[UUID] = mapped_column(Uuid)
    initial: Mapped[Decimal] = mapped_column(QUANTITY)
    consumed: Mapped[Decimal] = mapped_column(QUANTITY, default=0)
    released: Mapped[Decimal] = mapped_column(QUANTITY, default=0)
    remaining: Mapped[Decimal] = mapped_column(QUANTITY)
    actor_id: Mapped[UUID] = mapped_column(Uuid)
    comment: Mapped[str] = mapped_column(String(4000), default="")


class ReservationEntry(TenantEntityMixin, TenantBase):
    __tablename__ = "warehouse_reservation_entries"
    __table_args__ = (
        reference("reservation_id", "warehouse_reservations", "fk_stock_entry_reserve"),
        reference("document_line_id", "warehouse_document_lines", "fk_stock_entry_line"),
        UniqueConstraint(
            "tenant_id",
            "reservation_id",
            "document_line_id",
            name="uq_wms_entry_reservation_id_document_line_id",
        ),
        CheckConstraint("kind IN ('created','consumed','released') AND quantity > 0", name="entry"),
    )
    reservation_id: Mapped[UUID] = mapped_column(Uuid)
    document_line_id: Mapped[UUID | None] = mapped_column(Uuid)
    kind: Mapped[str] = mapped_column(String(16))
    quantity: Mapped[Decimal] = mapped_column(QUANTITY)
    actor_id: Mapped[UUID] = mapped_column(Uuid)


class StockCommand(TenantEntityMixin, TenantBase):
    __tablename__ = "warehouse_command_results"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "actor_id", "command", "key", name="uq_wms_command_actor_id_command_key"
        ),
    )
    actor_id: Mapped[UUID] = mapped_column(Uuid)
    command: Mapped[str] = mapped_column(String(40))
    key: Mapped[str] = mapped_column(String(128))
    fingerprint: Mapped[str] = mapped_column(String(64))
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB)


class StockHistory(TenantEntityMixin, TenantBase):
    __tablename__ = "warehouse_document_history"
    __table_args__ = (reference("document_id", "warehouse_documents", "fk_stock_history_doc"),)
    document_id: Mapped[UUID] = mapped_column(Uuid)
    actor_id: Mapped[UUID] = mapped_column(Uuid)
    action: Mapped[str] = mapped_column(String(32))
    details: Mapped[dict[str, Any]] = mapped_column(JSONB)
