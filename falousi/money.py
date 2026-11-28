"""Money is integer piasters everywhere. Floats exist only at the model boundary."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any


def to_pt(amount: Any) -> int:
    """Convert an EGP amount to rounded integer piasters."""
    return int((Decimal(str(amount)) * 100).to_integral_value(ROUND_HALF_UP))


def fmt(pt: int) -> str:
    """1,234 or 5.5 or -300: whole amounts drop the decimals."""
    return f"{Decimal(pt) / 100:,.2f}".rstrip("0").rstrip(".")


def csv_amount(pt: int) -> str:
    """Format integer piasters as fixed 2-decimal EGP string for CSV."""
    return f"{Decimal(pt) / 100:.2f}"
