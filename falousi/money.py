"""Money is integer piasters everywhere. Floats exist only at the model boundary."""

from decimal import ROUND_HALF_UP, Decimal


def to_pt(amount):
    return int((Decimal(str(amount)) * 100).to_integral_value(ROUND_HALF_UP))


def fmt(pt):
    """1,234 or 5.5 or -300: whole amounts drop the decimals."""
    return f"{Decimal(pt) / 100:,.2f}".rstrip("0").rstrip(".")


def csv_amount(pt):
    return f"{Decimal(pt) / 100:.2f}"
