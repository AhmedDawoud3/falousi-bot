"""Agent HTTP/Web routes mixin for chat, threads, inbox, proposals, follow-ups, and notes."""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Callable
from datetime import datetime
from importlib import import_module
from typing import TYPE_CHECKING, Any

from falousi import usage
from falousi.agent import followups, proposals, threads
from falousi.agent.state import RECENT_RUNS
from falousi.api import Invalid, _empty, _json, _text
from falousi.domain import dates
from falousi.storage.parallel import run_parallel


def _body_json(body: bytes | None) -> dict[str, Any]:
    try:
        return json.loads(body or b"{}")
    except ValueError as error:
        raise Invalid("body") from error


def _cfg(name: str) -> Any:
    return getattr(import_module("falousi.agent"), name)


class AgentWebMixin:
    """Mixin supplying web API endpoints owned by Coach Agent."""

    core: Any
    store: Any

    if TYPE_CHECKING:

        def __getattr__(self, name: str) -> Any: ...

    @staticmethod
    def _thread_of(value: str | None) -> str:
        thread = value or threads.QUICK
        if not threads.THREAD_ID.fullmatch(thread):
            raise Invalid("thread")
        return thread

    def web_chat(self, *, now: datetime, query: dict[str, str] | None = None, **_: Any) -> Any:
        threads.migrate(self.store, now)
        thread = self._thread_of((query or {}).get("thread"))
        row = threads.get(self.store, thread) or {}
        if thread != threads.QUICK and not row:
            return _empty(404)
        loaded = run_parallel(
            {
                "messages": lambda: threads.messages(self.store, thread),
                "proposals": lambda: self.store.rows("proposals"),
                "audit": lambda: self.store.rows("audit", "undone eq false"),
            }
        )
        rows = list(reversed(loaded["messages"][: _cfg("CHAT_SHOWN")]))
        proposals_by_key = {item["RowKey"]: item for item in loaded["proposals"]}
        still_done = {item["run_id"] for item in loaded["audit"]}
        through = row.get("through", "")
        shown = {"summarized_through": through} if any(i["RowKey"] == through for i in rows) else {}
        return _json(
            shown
            | {
                "thread": thread,
                "title": row.get("title", ""),
                "messages": [
                    self._message_view(item, proposals_by_key, still_done) for item in rows
                ],
            }
        )

    @staticmethod
    def _message_view(
        row: dict[str, Any],
        proposals_by_key: dict[str, dict[str, Any]],
        still_done: set[str],
    ) -> dict[str, Any]:
        return {
            "id": row["RowKey"],
            "role": row["role"],
            "text": row["text"],
            "source": row.get("source", "chat"),
            "created_utc": row.get("created_utc", ""),
            "run_id": row.get("run_id", ""),
            "changes": row.get("changes", 0),
            "undone": bool(row.get("run_id")) and row["run_id"] not in still_done,
            "proposals": [
                {
                    "id": key,
                    "type": item["type"],
                    "payload": json.loads(item["payload"]),
                    "reason": item["reason"],
                    "status": item["status"],
                }
                for key in json.loads(row.get("proposals") or "[]")
                if (item := proposals_by_key.get(key))
            ],
        }

    def web_chat_send(self, *, body: bytes, now: datetime, **_: Any) -> Any:
        data = _body_json(body)
        text = _text(data.get("text"), "text", 2000, True)
        thread = self._thread_of(data.get("thread"))
        if thread != threads.QUICK and not threads.get(self.store, thread):
            return _empty(404)
        self.chat(text, now, thread=thread)
        return self.web_chat(now=now, query={"thread": thread})

    def web_chat_clear(self, *, query: dict[str, str] | None = None, **_: Any) -> Any:
        threads.clear(self.store, self._thread_of((query or {}).get("thread")))
        return _json({"ok": True})

    def web_threads(self, *, now: datetime, **_: Any) -> Any:
        threads.migrate(self.store, now)
        threads.ensure(self.store, threads.QUICK, now)
        return _json({"threads": threads.listed(self.store), "quick": threads.QUICK})

    def web_new_thread(self, *, now: datetime, **_: Any) -> Any:
        return _json({"id": threads.create(self.store, now)})

    def web_rename_thread(self, thread: str, *, body: bytes, **_: Any) -> Any:
        if not threads.get(self.store, thread):
            return _empty(404)
        title = _text(_body_json(body).get("title"), "title", threads.TITLE_CHARS, True)
        threads.update(self.store, thread, title=title)
        return _json({"ok": True})

    def web_delete_thread(self, thread: str, **_: Any) -> Any:
        if thread == threads.QUICK:
            raise Invalid("thread")
        if not threads.get(self.store, thread):
            return _empty(404)
        threads.delete(self.store, thread)
        return _json({"ok": True})

    def web_routes(self) -> list[tuple[str, dict[str, Callable[..., Any]]]]:
        return [
            (r"inbox", {"GET": self.web_inbox}),
            (
                r"chat",
                {"GET": self.web_chat, "POST": self.web_chat_send, "DELETE": self.web_chat_clear},
            ),
            (r"threads", {"GET": self.web_threads, "POST": self.web_new_thread}),
            (
                r"threads/([\w-]{1,40})",
                {"PATCH": self.web_rename_thread, "DELETE": self.web_delete_thread},
            ),
            (r"proposals/([\w-]+)/approve", {"POST": self.web_approve}),
            (r"proposals/([\w-]+)/reject", {"POST": self.web_reject}),
            (r"runs/([\w-]+)/undo", {"POST": self.web_undo}),
            (r"notes/([\w-]+)", {"DELETE": self.web_delete_note}),
            (r"followups", {"GET": self.web_followups}),
            (r"followups/([\w-]{1,40})", {"DELETE": self.web_cancel_followup}),
        ]

    def _recent_runs(self) -> list[dict[str, Any]]:
        if hasattr(self.store, "newest_rows"):
            return self.store.newest_rows("agentruns", RECENT_RUNS)
        return self.store.rows("agentruns")[:RECENT_RUNS]

    def web_inbox(self, *, now: datetime, **_: Any) -> Any:
        loaded = run_parallel(
            {
                "audit": lambda: self.store.rows("audit"),
                "runs": self._recent_runs,
                "insight": lambda: self.store.get("state", "insight"),
                "proposals": lambda: self.store.rows("proposals", "status eq 'open'"),
                "notes": lambda: self.store.rows("agentnotes"),
                "followups": lambda: followups.waiting(self.store),
                "usage": lambda: self.store.get("state", usage._row(now)),
            }
        )
        changes: dict[str, int] = defaultdict(int)
        undone: dict[str, int] = defaultdict(int)
        for row in loaded["audit"]:
            changes[row["run_id"]] += 1
            undone[row["run_id"]] += 1 if row.get("undone") else 0
        runs = loaded["runs"]
        insight = loaded["insight"] or {}
        return _json(
            {
                "proposals": [
                    {
                        "id": row["RowKey"],
                        "type": row["type"],
                        "payload": json.loads(row["payload"]),
                        "reason": row["reason"],
                    }
                    for row in loaded["proposals"]
                ],
                "runs": [
                    {
                        "id": row["RowKey"],
                        "trigger": row["trigger"],
                        "status": row["status"],
                        "summary": row.get("summary", ""),
                        "created_utc": row.get("created_utc", ""),
                        "trace": row.get("trace", ""),
                        "changes": changes[row["RowKey"]],
                        "undone": bool(changes[row["RowKey"]])
                        and undone[row["RowKey"]] == changes[row["RowKey"]],
                    }
                    for row in runs
                ],
                "insight": insight.get("text", ""),
                "notes": [{"id": row["RowKey"], "text": row["text"]} for row in loaded["notes"]],
                "followups": [followups.view(row) for row in loaded["followups"]],
                "usage": {
                    "usd": round(usage.month_usd(self.store, now), 2),
                    "cap": usage.cap_usd(),
                    "over": usage.over_cap(self.store, now),
                },
            }
        )

    def web_approve(self, key: str, *, now: datetime, **_: Any) -> Any:
        row = self.store.get("proposals", key)
        if not row or row["status"] != "open":
            return _empty(404)
        try:
            proposals.apply(self.core, row["type"], json.loads(row["payload"]), now)
        except ValueError as error:
            raise Invalid(str(error)) from error
        self.store.merge("proposals", key, {"status": "approved"})
        return _json({"ok": True})

    def web_reject(self, key: str, *, now: datetime | None = None, **_: Any) -> Any:
        row = self.store.get("proposals", key)
        if not row:
            return _empty(404)
        if row.get("status") == "open":
            proposals.on_reject(
                self.core, row["type"], json.loads(row["payload"]), now or datetime.now(dates.TZ)
            )
        self.store.merge("proposals", key, {"status": "rejected"})
        return _json({"ok": True})

    def web_undo(self, run_id: str, **_: Any) -> Any:
        return _json({"undone": self.undo_run(run_id)})

    def web_followups(self, **_: Any) -> Any:
        return _json({"followups": [followups.view(row) for row in followups.waiting(self.store)]})

    def web_cancel_followup(self, followup_id: str, **_: Any) -> Any:
        row = self.store.get("state", followups.key(followup_id))
        if not row or row.get("status") != "pending":
            return _empty(404)
        self.store.merge("state", followups.key(followup_id), {"status": "cancelled"})
        return _json({"ok": True})

    def web_delete_note(self, key: str, **_: Any) -> Any:
        if self.store.get("agentnotes", key):
            self.store.delete("agentnotes", key)
        return _json({"ok": True})
