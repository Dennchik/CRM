"""Внешние команды количественного учёта WMS."""

from datetime import UTC, datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

from app.modules.warehouse.domain import StockError, quantity


class CommandModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class QuantityCommand(CommandModel):
    quantity: Annotated[str, Field(strict=True, max_length=40)]

    @field_validator("quantity")
    @classmethod
    def validate_quantity(cls, value: str) -> str:
        try:
            return format(quantity(value, allow_zero=True).normalize(), "f")
        except StockError as exc:
            raise ValueError(str(exc)) from exc


class DocumentLineCreate(QuantityCommand):
    product_id: UUID


class DocumentCreate(CommandModel):
    kind: Literal["receipt", "issue", "transfer", "adjustment"]
    warehouse_id: UUID
    target_warehouse_id: UUID | None = None
    document_at: AwareDatetime = Field(default_factory=lambda: datetime.now(UTC))
    comment: str = Field(default="", max_length=4000)
    lines: list[DocumentLineCreate] = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def validate_document(self) -> "DocumentCreate":
        if (self.kind == "transfer") != (self.target_warehouse_id is not None):
            raise ValueError("Целевой склад указывается только для перемещения.")
        if self.target_warehouse_id == self.warehouse_id:
            raise ValueError("Склады перемещения должны различаться.")
        if len({line.product_id for line in self.lines}) != len(self.lines):
            raise ValueError("Товар встречается в документе один раз.")
        if self.kind == "adjustment" and not self.comment.strip():
            raise ValueError("Укажите причину инвентаризационной корректировки.")
        if self.kind != "adjustment" and any(
            quantity(line.quantity, allow_zero=True) == 0 for line in self.lines
        ):
            raise ValueError("Количество должно быть положительным.")
        return self


class DocumentSource(CommandModel):
    entity_type: Literal["company", "deal"]
    entity_id: UUID


class DocumentFromCrmCreate(DocumentCreate):
    source: DocumentSource


class ReservationUse(QuantityCommand):
    reservation_id: UUID
    product_id: UUID


class DocumentPost(CommandModel):
    expected_version: int = Field(ge=1)
    reservations: list[ReservationUse] = Field(default_factory=list, max_length=200)

    @model_validator(mode="after")
    def unique_reservations(self) -> "DocumentPost":
        if len({use.reservation_id for use in self.reservations}) != len(self.reservations):
            raise ValueError("Резерв указан повторно.")
        return self


class DocumentEdit(DocumentCreate):
    expected_version: int = Field(ge=1)


class ReasonCommand(CommandModel):
    expected_version: int = Field(ge=1)
    reason: str = Field(min_length=1, max_length=4000, pattern=r"\S")


class ReserveCreate(QuantityCommand):
    warehouse_id: UUID
    product_id: UUID
    comment: str = Field(default="", max_length=4000)


class UnitCreate(CommandModel):
    label: str = Field(min_length=1, max_length=24, pattern=r"\S")
    quantity_scale: int = Field(ge=0, le=6)


class DocumentLineResponse(CommandModel):
    id: UUID
    product_id: UUID
    quantity: str
    snapshot: dict[str, str]
    stock_version: int | None
    counted_from: str | None


class DocumentResponse(CommandModel):
    id: UUID
    number: str
    kind: Literal["receipt", "issue", "transfer", "adjustment", "reversal"]
    status: Literal["draft", "posted", "cancelled", "reversed"]
    version: int
    warehouse_id: UUID
    target_warehouse_id: UUID | None
    warehouse_name: str | None = None
    target_warehouse_name: str | None = None
    reversal_of_id: UUID | None
    document_at: datetime
    created_at: datetime | None = None
    actor_id: UUID | None = None
    posted_at: datetime | None
    posted_by: UUID | None = None
    comment: str
    lines: list[DocumentLineResponse]


class DocumentPage(CommandModel):
    items: list[DocumentResponse]
    total: int
    limit: int
    offset: int


class BalanceResponse(CommandModel):
    warehouse_id: UUID
    product_id: UUID
    warehouse_name: str
    product_name: str
    product_sku: str
    unit: str
    on_hand: str
    reserved: str
    available: str
    stock_version: int


class BalancePage(CommandModel):
    items: list[BalanceResponse]
    total: int
    limit: int
    offset: int


class ReservationResponse(CommandModel):
    id: UUID
    warehouse_id: UUID
    product_id: UUID
    initial: str
    remaining: str
    consumed: str
    released: str
    status: Literal["active", "closed"]
    comment: str


class MovementResponse(CommandModel):
    id: UUID
    document_line_id: UUID
    warehouse_id: UUID
    product_id: UUID
    warehouse_name: str
    product_name: str
    product_sku: str
    unit: str
    quantity: str
    created_at: datetime
    reverses_movement_id: UUID | None


class DocumentHistoryResponse(CommandModel):
    action: str
    actor_id: UUID
    created_at: datetime
    details: dict[str, Any]


class UnitResponse(UnitCreate):
    id: UUID
