"""Проверки точных количественных правил WMS."""

from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.modules.warehouse.domain import (
    MAX_QUANTITY,
    StockError,
    after_issue,
    checked_balance,
    quantity,
)
from app.modules.warehouse.stock_schemas import DocumentCreate, DocumentPost, QuantityCommand
from app.platform_core.authorization.permissions import has_permission


@pytest.mark.parametrize(
    "value",
    [
        "NaN",
        "Infinity",
        "-Infinity",
        "-1",
        "0",
        "1.0000001",
        "1e1000000",
        "1e-1000000",
        "x",
        "1000000000000000000",
    ],
)
def test_invalid_quantity(value: str) -> None:
    with pytest.raises(StockError):
        quantity(value)


@pytest.mark.parametrize(
    "value,scale,expected",
    [("1.250000", 6, "1.25"), ("1.0000000", 0, "1"), (str(MAX_QUANTITY), 6, str(MAX_QUANTITY))],
)
def test_exact_quantity(value: str, scale: int, expected: str) -> None:
    assert quantity(value, scale) == Decimal(expected)


def test_piece_precision_and_float_rejected() -> None:
    with pytest.raises(StockError):
        quantity("1.5", 0)
    with pytest.raises(ValidationError):
        QuantityCommand(quantity=1.5)


def test_own_reserve_consumption() -> None:
    assert after_issue(Decimal(10), Decimal(4), Decimal(3), Decimal(3)) == (Decimal(7), Decimal(1))


@pytest.mark.parametrize(
    "hand,reserved,amount,consumed", [(10, 4, 7, 0), (10, 4, 3, 4), (10, 4, 5, 5), (10, 0, 11, 0)]
)
def test_no_free_or_foreign_reserved_stock(
    hand: int, reserved: int, amount: int, consumed: int
) -> None:
    with pytest.raises(StockError):
        after_issue(Decimal(hand), Decimal(reserved), Decimal(amount), Decimal(consumed))


def test_balance_overflow_and_reserved_shortage() -> None:
    for hand, reserved in [(MAX_QUANTITY + 1, Decimal(0)), (Decimal(2), Decimal(3))]:
        with pytest.raises(StockError):
            checked_balance(hand, reserved)


@pytest.mark.parametrize("kind,target", [("receipt", True), ("transfer", False)])
def test_invalid_transfer_shape(kind: str, target: bool) -> None:
    with pytest.raises(ValidationError):
        DocumentCreate.model_validate(
            {
                "kind": kind,
                "warehouse_id": str(uuid4()),
                "target_warehouse_id": str(uuid4()) if target else None,
                "lines": [{"product_id": str(uuid4()), "quantity": "1"}],
            }
        )


def test_duplicate_product_and_empty_adjustment_reason() -> None:
    product = str(uuid4())
    for data in [
        {"kind": "receipt", "lines": [{"product_id": product, "quantity": "1"}] * 2},
        {"kind": "adjustment", "lines": [{"product_id": product, "quantity": "0"}]},
    ]:
        with pytest.raises(ValidationError):
            DocumentCreate.model_validate({"warehouse_id": str(uuid4()), **data})


def test_reserve_duplicates_rejected() -> None:
    reserve = {"reservation_id": str(uuid4()), "product_id": str(uuid4()), "quantity": "1"}
    with pytest.raises(ValidationError):
        DocumentPost.model_validate({"expected_version": 1, "reservations": [reserve, reserve]})


def test_member_can_prepare_but_not_post_reverse_or_reserve() -> None:
    assert has_permission("member", "warehouse.document.manage")
    for permission in (
        "warehouse.document.post",
        "warehouse.document.reverse",
        "warehouse.reservation.manage",
    ):
        assert not has_permission("member", permission)
        assert has_permission("owner", permission)
        assert has_permission("admin", permission)
        assert not has_permission("unknown", permission)
