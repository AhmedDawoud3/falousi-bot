"""Chat threads. Each keeps its own messages and its own summary of older turns; the profile, the agent's notes and
the lessons are shared by all of them. Telegram and the capture bar always write to QUICK, which also holds the one
conversation from before threads. A thread is a `state` row "thread-<id>"; its messages are `chat` rows with `thread`."""

import re
from uuid import uuid4

QUICK = "quick"
THREAD_ID = re.compile(r"[\w-]{1,40}")
TITLE_CHARS = 60
_PREFIX = "thread-"


def _key(thread):
    return _PREFIX + thread


def get(store, thread):
    return store.get("state", _key(thread))


def ensure(store, thread, now):
    """The thread's row, made if it is new."""
    row = get(store, thread)
    if row:
        return row
    fields = {"title": "", "summary": "", "through": "", "created_utc": now.isoformat(), "updated_utc": now.isoformat()}
    store.merge("state", _key(thread), fields)
    return fields


def create(store, now):
    thread = uuid4().hex[:12]
    ensure(store, thread, now)
    return thread


def update(store, thread, **fields):
    store.merge("state", _key(thread), fields)


def listed(store):
    """Newest activity first."""
    rows = store.rows("state", f"RowKey ge '{_PREFIX}' and RowKey lt 'thread.'")
    views = [{"id": row["RowKey"][len(_PREFIX) :], "title": row.get("title", ""), "updated_utc": row.get("updated_utc", "")} for row in rows]
    return sorted(views, key=lambda view: view["updated_utc"], reverse=True)


def messages(store, thread):
    """Newest first."""
    return store.rows("chat", f"thread eq '{thread}'")


def clear(store, thread):
    """Start over: the messages and summary go, the thread and the shared memory stay."""
    for row in messages(store, thread):
        store.delete("chat", row["RowKey"])
    if get(store, thread):
        update(store, thread, summary="", through="")


def delete(store, thread):
    clear(store, thread)
    for row in (_key(thread), f"ask-first-{thread}"):
        if store.get("state", row):
            store.delete("state", row)


def migrate(store, now):
    """Once: messages from before threads join QUICK, with the summary that was kept as a shared note."""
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
    for table, row in (("agentnotes", "chat-summary"), ("state", "chat-summary"), ("state", "ask-first-chat")):
        if store.get(table, row):
            store.delete(table, row)
    store.merge("state", "threads-v1", {"at": now.isoformat()})
