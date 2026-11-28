"""Scheduled agent self check-ins persisted under `state` as `followup-<id>`."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

MAX_PENDING = 10
MAX_DAYS = 90
DEFAULT_HOUR = 9  # Cairo
TASK_CHARS = 300
_PREFIX = "followup-"


def key(followup_id: str) -> str:
    return _PREFIX + followup_id


def waiting(store: Any) -> list[dict[str, Any]]:
    """Pending follow-ups sorted soonest first."""
    rows = store.rows("state", f"RowKey ge '{_PREFIX}' and RowKey lt 'followup.'")
    pending = [row for row in rows if row.get("status") == "pending"]
    return sorted(pending, key=lambda row: (row["due_date"], row["hour"]))


def check(store: Any, due_date: str, hour: int, today: date) -> str | None:
    """Return refusal reason if invalid, else None."""
    try:
        when = date.fromisoformat(due_date)
    except ValueError:
        return "The date must be YYYY-MM-DD."
    if when < today or when > today + timedelta(days=MAX_DAYS):
        return f"The date must be from today to {MAX_DAYS} days ahead."
    if not 0 <= hour <= 23:
        return "The hour must be 0 to 23."
    if len(waiting(store)) >= MAX_PENDING:
        return f"{MAX_PENDING} follow-ups are already waiting. Cancel one first."
    return None


def due(store: Any, local_now: datetime) -> list[dict[str, Any]]:
    """Follow-ups whose Cairo date and hour have arrived."""
    today, hour = local_now.date().isoformat(), local_now.hour
    return [row for row in waiting(store) if (row["due_date"], row["hour"]) <= (today, hour)]


def view(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row["RowKey"][len(_PREFIX) :],
        "date": row["due_date"],
        "hour": row["hour"],
        "task": row["task"],
        "booked_utc": row.get("booked_utc", ""),
    }
