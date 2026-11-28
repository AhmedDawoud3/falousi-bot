"""Calendar rules in the owner's timezone. Egypt observes DST."""

from __future__ import annotations

import calendar
import os
import re
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

TIME_RE = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")
TIME_OPT_SEC_RE = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d(?::[0-5]\d)?$")

TZ = ZoneInfo(os.environ.get("TIMEZONE", "Africa/Cairo"))


def local_date(now: datetime, offset_days: int = 0) -> str:
    """Return 'YYYY-MM-DD' in owner's timezone shifted by offset_days."""
    return (now.astimezone(TZ).date() + timedelta(days=offset_days)).isoformat()


def month_of(date_str: str) -> str:
    """Extract 'YYYY-MM' prefix from an ISO date string."""
    return date_str[:7]


def current_month(now: datetime) -> str:
    """Return current 'YYYY-MM' in owner's timezone."""
    return month_of(local_date(now))


def epoch_ms(moment: datetime) -> int:
    """Return Unix epoch timestamp in milliseconds."""
    return int(moment.timestamp() * 1000)


def month_start_ms(month: str) -> int:
    """Return epoch milliseconds at start of `YYYY-MM` in owner's timezone."""
    year, number = map(int, month.split("-"))
    return epoch_ms(datetime(year, number, 1, tzinfo=TZ))


def day_start_ms(day: str) -> int:
    """The first moment of a Cairo date, `YYYY-MM-DD`."""
    year, number, dom = map(int, day.split("-"))
    return epoch_ms(datetime(year, number, dom, tzinfo=TZ))


def days_left(now: datetime) -> int:
    """Days left in the month, counting today."""
    today = now.astimezone(TZ).date()
    return calendar.monthrange(today.year, today.month)[1] - today.day + 1


def local_time(iso_utc: str) -> str:
    """Format an ISO UTC timestamp as 'HH:MM' in owner's timezone."""
    return datetime.fromisoformat(iso_utc).astimezone(TZ).strftime("%H:%M")


def valid_time(value: Any) -> str | None:
    """Return 24-hour 'HH:MM' if valid, else None."""
    return value if isinstance(value, str) and TIME_RE.fullmatch(value) else None


def normalize_time(value: Any) -> str | None:
    """Accept 'HH:MM' or 'HH:MM:SS' and return 'HH:MM', else None."""
    return value[:5] if isinstance(value, str) and TIME_OPT_SEC_RE.fullmatch(value) else None
