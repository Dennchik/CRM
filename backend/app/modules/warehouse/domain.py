"""Чистые правила количественного учёта; без зависимостей от транспорта и БД."""

from decimal import Decimal, InvalidOperation

MAX_QUANTITY = Decimal("999999999999999999.999999")
ZERO = Decimal(0)


class StockError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def quantity(value: str | Decimal, scale: int = 6, *, allow_zero: bool = False) -> Decimal:
    if not 0 <= scale <= 6:
        raise StockError("invalid_quantity_scale", "Точность единицы должна быть от 0 до 6.")
    if not isinstance(value, (str, Decimal)):
        raise StockError("invalid_quantity", "Количество передаётся точной десятичной строкой.")
    try:
        result = Decimal(value)
        if not result.is_finite() or result.copy_abs() > MAX_QUANTITY:
            raise InvalidOperation
        if result != result.quantize(Decimal(1).scaleb(-scale)):
            raise InvalidOperation
    except (InvalidOperation, ValueError):
        raise StockError("invalid_quantity", "Недопустимое количество или точность.") from None
    if result < 0 or (result == 0 and not allow_zero):
        raise StockError("invalid_quantity", "Количество должно быть положительным.")
    return result


def checked_balance(on_hand: Decimal, reserved: Decimal) -> None:
    if on_hand < reserved or reserved < 0:
        raise StockError("insufficient_stock", "Недостаточно доступного остатка.")
    if on_hand > MAX_QUANTITY:
        raise StockError("quantity_overflow", "Превышен допустимый остаток.")


def after_issue(
    on_hand: Decimal, reserved: Decimal, amount: Decimal, consumed: Decimal = ZERO
) -> tuple[Decimal, Decimal]:
    quantity(amount)
    quantity(consumed, allow_zero=True)
    if consumed > amount or consumed > reserved:
        raise StockError("invalid_reservation", "Резерв не соответствует расходу.")
    result = on_hand - amount, reserved - consumed
    checked_balance(*result)
    return result
