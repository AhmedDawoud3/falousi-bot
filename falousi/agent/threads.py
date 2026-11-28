"""Chat threads sharing agent memory while keeping separate message histories and summaries."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any
from uuid import uuid4

QUICK = "quick"
THREAD_ID = re.compile(r"[\w-]{1,40}")
TITLE_CHARS = 60
_PREFIX = "thread-"


def _key(thread: str) -> str:
    return _PREFIX + thread


def get(store: Any, thread: str) -> dict[str, Any] | None:
    return store.get("state", _key(thread))


def ensure(store: Any, thread: str, now: datetime) -> dict[str, Any]:
    """Return the thread's state row, creating it if new."""
    row = get(store, thread)
    if row:
        return row
    fields: dict[str, Any] = {
        "title": "",
        "summary": "",
        "through": "",
        "created_utc": now.isoformat(),
        "updated_utc": now.isoformat(),
    }
    store.merge("state", _key(thread), fields)
    return fields


def create(store: Any, now: datetime) -> str:
    thread = uuid4().hex[:12]
    ensure(store, thread, now)
    return thread


def update(store: Any, thread: str, **fields: Any) -> None:
    store.merge("state", _key(thread), fields)


def listed(store: Any) -> list[dict[str, Any]]:
    """Return thread summaries sorted newest activity first."""
    rows = store.rows("state", f"RowKey ge '{_PREFIX}' and RowKey lt 'thread.'")
    views = [
        {
            "id": row["RowKey"][len(_PREFIX) :],
            "title": row.get("title", ""),
            "updated_utc": row.get("updated_utc", ""),
        }
        for row in rows
    ]
    return sorted(views, key=lambda view: view["updated_utc"], reverse=True)


def messages(store: Any, thread: str) -> list[dict[str, Any]]:
    """Return thread chat rows newest first."""
    return store.rows("chat", f"thread eq '{thread}'")


def clear(store: Any, thread: str) -> None:
    """Clear thread messages and summary while keeping shared memory."""
    for row in messages(store, thread):
        store.delete("chat", row["RowKey"])
    if get(store, thread):
        update(store, thread, summary="", through="")


def delete(store: Any, thread: str) -> None:
    clear(store, thread)
    for row in (_key(thread), f"ask-first-{thread}"):
        if store.get("state", row):
            store.delete("state", row)


def migrate(store: Any, now: datetime) -> None:
    """Once: move pre-thread chat rows into QUICK with their summary."""
    if store.get("state", "threads-v1"):
        return
    legacy = [row for row in store.rows("chat") if not row.get("thread")]
    if legacy:
        ensure(store, QUICK, now)
        note = store.get("agentnotes", "chat-summary") or {}
        marker = store.get("state", "chat-summary") or {}
        update(store, QUICK, summary=note.get("text", ""), through=marker.get("through", ""))
        for row in legacy:
            store.merge("chat", row["RowKey"], {"thread": QUICK})
    for table, row in (
        ("agentnotes", "chat-summary"),
        ("state", "chat-summary"),
        ("state", "ask-first-chat"),
    ):
        if store.get(table, row):
            store.delete(table, row)
    store.merge("state", "threads-v1", {"at": now.isoformat()})
