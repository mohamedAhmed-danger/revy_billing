
from decimal import Decimal, InvalidOperation


def to_minor_units(value: str) -> int:

    try:
        amount = Decimal(value)

    except (InvalidOperation, ValueError, TypeError):
        raise ValueError("Invalid monetary amount.")

    if not amount.is_finite():
        raise ValueError("Invalid monetary amount.")

    if amount < 0:
        raise ValueError("Amount cannot be negative.")

    if amount > Decimal("1000000000"):
        raise ValueError("Amount exceeds the allowed limit.")

    minor_units = amount * 100

    if minor_units != minor_units.to_integral_value():
        raise ValueError(
            "Amount supports up to two decimal places."
        )

    return int(minor_units)


def from_minor_units(value: int) -> Decimal:

    return Decimal(value) / Decimal("100")


def format_money(value: int) -> str:

    return f"{from_minor_units(value):,.2f}"
