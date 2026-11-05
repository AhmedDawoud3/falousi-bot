"""Check-ins the agent books for itself ("remind me Friday if the refund came", "look at fuel again in 10 days"). At most
MAX_PENDING wait at once, none more than MAX_DAYS ahead. The hourly tick runs each one once, as a small job, and the
owner sees and cancels them on the web. A follow-up is a `state` row "followup-<id>"."""

from datetime import date, timedelta

MAX_PENDING = 10
MAX_DAYS = 90
DEFAULT_HOUR = 9  # Cairo
TASK_CHARS = 300
_PREFIX = "followup-"


def key(followup_id):
    return _PREFIX + followup_id


def waiting(store):
    """Pending follow-ups, soonest first."""
    rows = store.rows("state", f"RowKey ge '{_PREFIX}' and RowKey lt 'followup.'")
    pending = [row for row in rows if row.get("status") == "pending"]
    return sorted(pending, key=lambda row: (row["due_date"], row["hour"]))


def check(store, due_date, hour, today):
    """Why a booking can't be made, or None."""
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


def due(store, local_now):
    """Follow-ups whose Cairo date and hour have come."""
    today, hour = local_now.date().isoformat(), local_now.hour
    return [row for row in waiting(store) if (row["due_date"], row["hour"]) <= (today, hour)]


def view(row):
    return {"id": row["RowKey"][len(_PREFIX) :], "date": row["due_date"], "hour": row["hour"], "task": row["task"], "booked_utc": row.get("booked_utc", "")}
