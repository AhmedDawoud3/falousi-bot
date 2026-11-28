"""Coach & chat agent service: runs LangGraph tool sessions, threads, alerts, and routes."""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Callable, Sequence
from datetime import datetime, timedelta
from typing import Any
from uuid import uuid4

from falousi import trace, usage
from falousi.agent import followups, proposals, threads
from falousi.agent.graph import run_agent_graph
from falousi.agent.nodes.context import render_chat_guide, summarize_chat, title_thread
from falousi.agent.state import (
    CHAT_TURNS,
    DAILY_HOUR,
    NEARBY_ROWS,
    RECEIPT_MINUTES,
    RECENT_RUNS,
    SENT_JOBS,
    SUMMARY_MESSAGES,
    SUMMARY_OVERLAP,
    WEEKLY_DAY,
    WHERE,
)
from falousi.agent.tools import CHAT_TOOLS, INCOME_TOOLS, READ_TOOLS, Guard, Toolbox
from falousi.api import Invalid, _empty, _json, _text
from falousi.domain import dates, messages, policy
from falousi.domain.money import fmt
from falousi.storage.audit import Audit
from falousi.storage.store import time_key


def _body_json(body: bytes | None) -> dict[str, Any]:
    try:
        return json.loads(body or b"{}")
    except ValueError as error:
        raise Invalid("body") from error


def _cfg(name: str) -> Any:
    import falousi.agent as agent_pkg

    return getattr(agent_pkg, name)


class Agent:
    def __init__(
        self,
        core: Any,
        client: Any,
        deployment: str,
        send: Callable[..., Any],
        max_steps: int = 20,
        every_n_entries: int = 20,
        max_messages: int = 3,
        reasoning_effort: str = "medium",
    ) -> None:
        self.core = core
        self.store = core.store
        self.client = client
        self.deployment = deployment
        self.send = send
        self.max_steps = max_steps
        self.every_n_entries = every_n_entries
        self.max_messages = max_messages
        self.reasoning_effort = reasoning_effort
        self.audit = Audit(core.store)
        self.tools = Toolbox(core, self.audit, self._send_limited)

    def run(
        self,
        trigger: str,
        job: str,
        now: datetime,
        read_only: bool = False,
        tools: Sequence[type[Any]] | None = None,
        history: Sequence[Any] | None = None,
        guide: str = "",
        run_id: str | None = None,
        max_steps: int | None = None,
        seconds: float | None = None,
        guard: Any = None,
    ) -> str:
        """One traced LangGraph run; returns final text or '' when stopped/capped."""
        with trace.step(f"agent {trigger}", "agent", input=job, read_only=read_only) as step:
            step.output = run_agent_graph(
                self,
                trigger,
                job,
                now,
                read_only=read_only,
                tools=tools,
                history=history,
                guide=guide,
                run_id=run_id,
                max_steps=max_steps,
                seconds=seconds,
                guard=guard,
                trace_step=step,
            )
            trace.searchable(step.output)
            return step.output

    def _tell_cap_once(self, now: datetime) -> None:
        row = f"ai-cap-told-{now.strftime('%Y-%m')}"
        if not self.store.get("state", row):
            self.store.merge("state", row, {"at": now.isoformat()})
            self.send(messages.AI_CAP)

    def chat(
        self,
        text: str,
        now: datetime,
        source: str = "chat",
        thread: str | None = None,
    ) -> str:
        return self.chat_turn(text, now, source, thread)["text"]

    def chat_turn(
        self,
        text: str,
        now: datetime,
        source: str = "chat",
        thread: str | None = None,
    ) -> dict[str, Any]:
        """Answer one owner chat turn from web, capture bar, or Telegram with undo metadata."""
        threads.migrate(self.store, now)
        thread_id = threads.QUICK if source in WHERE or not thread else thread
        row = threads.ensure(self.store, thread_id, now)
        self._chat_save("user", text, now, 0, source=source, thread=thread_id)
        proposals_made: list[str] = []
        run_id: str | None = None
        guard: Guard | None = None
        if usage.over_cap(self.store, now):
            reply = messages.AI_CAP
        else:
            if thread_id != threads.QUICK and not row.get("title"):
                title = (
                    title_thread(self.client, self.deployment, text, self._spent(now))
                    or text[: threads.TITLE_CHARS]
                )
                threads.update(self.store, thread_id, title=title)
            rows = threads.messages(self.store, thread_id)
            self._summarize(thread_id, rows, now)
            history = [
                {"role": item["role"], "content": item["text"]}
                for item in reversed(rows[:CHAT_TURNS])
            ]
            run_id = time_key(dates.epoch_ms(now), uuid4().hex[:8])
            summary = (threads.get(self.store, thread_id) or {}).get("summary", "")
            receipt = self._recent_receipt(now)
            guide = render_chat_guide(summary, receipt, RECEIPT_MINUTES, source)
            guard = Guard(self.store, thread_id, [receipt] if receipt else ())
            reply = (
                self.run(
                    "chat",
                    text,
                    now,
                    tools=CHAT_TOOLS,
                    history=history,
                    guide=guide,
                    run_id=run_id,
                    max_steps=_cfg("CHAT_MAX_STEPS"),
                    seconds=_cfg("CHAT_SECONDS"),
                    guard=guard,
                )
                or messages.ASK_FAILED
            )
            proposals_made = [
                item["RowKey"] for item in self.store.rows("proposals", f"run_id eq '{run_id}'")
            ]
        changes = guard.changes if guard else 0
        self._chat_save(
            "assistant",
            reply,
            now,
            1,
            proposals_made,
            source,
            run_id if (changes and run_id) else "",
            changes,
            thread_id,
        )
        threads.update(self.store, thread_id, updated_utc=now.isoformat())
        return {"text": reply, "run_id": run_id if (changes and run_id) else "", "changes": changes}

    def _recent_receipt(self, now: datetime) -> str:
        row = self.store.get("state", "last-receipt")
        if not row or now - datetime.fromisoformat(row["at"]) > timedelta(minutes=RECEIPT_MINUTES):
            return ""
        return str(row["row"])

    def _spent(self, now: datetime) -> Callable[[Any], None]:
        return lambda spent: usage.record(self.store, now, self.deployment, spent)

    def _summarize(self, thread: str, rows: list[dict[str, Any]], now: datetime) -> None:
        if len(rows) <= CHAT_TURNS:
            return
        for _ in range(_cfg("SUMMARY_CALLS")):
            row = threads.get(self.store, thread) or {}
            through = row.get("through", "")
            if through and rows[CHAT_TURNS]["RowKey"] >= through:
                return
            waiting = [
                item
                for item in rows[CHAT_TURNS - SUMMARY_OVERLAP :]
                if not through or item["RowKey"] < through
            ]
            fold = waiting[-SUMMARY_MESSAGES:]
            turns = [(item["role"], item["text"]) for item in reversed(fold)]
            summary = summarize_chat(
                self.client, self.deployment, row.get("summary", ""), turns, self._spent(now)
            )
            if not summary:
                return
            threads.update(self.store, thread, summary=summary, through=fold[0]["RowKey"])

    def split_income(self, income_key: str, now: datetime) -> str:
        """Propose an allocation split for one income in income mode."""
        row = self.store.get("transactions", income_key)
        if self.core.mode() != "income" or not row or row.get("deleted") or row["kind"] != "income":
            return ""
        if self.core.split_of(income_key) or proposals.open_splits(self.store, income_key):
            return ""
        run_id = time_key(dates.epoch_ms(now), uuid4().hex[:8])
        job = _cfg("JOBS")["income"].format(
            id=income_key, amount=fmt(row["amount_pt"]), date=row["date"], note=row.get("note", "")
        )
        if not usage.over_cap(self.store, now):
            self.run("income", job, now, tools=INCOME_TOOLS, run_id=run_id)
        made = [
            item
            for item in self.store.rows("proposals", f"run_id eq '{run_id}'")
            if item["type"] == "allocation"
        ]
        if made:
            text = self.split_text(made[0])
            self._chat_save("assistant", text, now, 0, [item["RowKey"] for item in made])
        else:
            text = messages.SPLIT_MANUAL.format(amount=fmt(row["amount_pt"]))
        self.send(text)
        return text

    @staticmethod
    def split_text(proposal: dict[str, Any]) -> str:
        payload = json.loads(proposal["payload"])
        lines = [
            f"• {label}: {fmt(payload[name])} ج"
            for name, label in messages.SPLIT_BUCKETS.items()
            if payload.get(name)
        ]
        lines += [
            f"• «{goal['name']}»: {fmt(goal['pt'])} ج" for goal in payload["goals"] if goal["pt"]
        ]
        if payload["unassigned"]:
            lines.append(f"• {messages.SPLIT_UNASSIGNED}: {fmt(payload['unassigned'])} ج")
        return messages.SPLIT_PROPOSED.format(
            amount=fmt(payload["income"]), lines="\n".join(lines), reason=proposal["reason"]
        )

    def _chat_save(
        self,
        role: str,
        text: str,
        now: datetime,
        order: int,
        proposal_keys: Sequence[str] = (),
        source: str = "chat",
        run_id: str = "",
        changes: int = 0,
        thread: str = threads.QUICK,
    ) -> None:
        key = time_key(dates.epoch_ms(now) + order, uuid4().hex[:8])
        fields = {
            "role": role,
            "text": text[:4000],
            "proposals": json.dumps(list(proposal_keys)),
            "source": source,
            "thread": thread,
            "run_id": run_id,
            "changes": changes,
            "created_utc": now.isoformat(),
        }
        self.store.merge("chat", key, fields)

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
        rows = list(reversed(threads.messages(self.store, thread)[: _cfg("CHAT_SHOWN")]))
        proposals_by_key = {item["RowKey"]: item for item in self.store.rows("proposals")}
        still_done = {item["run_id"] for item in self.store.rows("audit", "undone eq false")}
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

    def check_entries(self, keys: Sequence[str], now: datetime) -> list[str]:
        """Alert the owner on flagged new spending entries (duplicates or anomalies)."""
        alerted: list[str] = []
        for key in keys:
            row = self.store.get("transactions", key)
            if not row or row.get("deleted") or usage.over_cap(self.store, now):
                continue
            nearby = self.store.transactions_since(
                dates.epoch_ms(now) - policy.DUPLICATE_MINUTES * 60_000 * 2
            )
            same_note = [
                item
                for item in self.store.newest_transactions(NEARBY_ROWS)
                if item["kind"] == "free"
            ]
            flags = policy.entry_flags(row, nearby, same_note)
            if not flags or not self._take_alert(now):
                continue
            job = _cfg("JOBS")["entry"].format(
                amount=fmt(policy.my_share(row)),
                note=row.get("note", ""),
                date=row["date"],
                found=self._found(flags),
            )
            text = self.run("entry", job, now, tools=READ_TOOLS, max_steps=4)
            if not text:
                continue
            if any(flag["kind"] == "duplicate" for flag in flags):
                from falousi.telegram import duplicate_buttons

                self.send(text, duplicate_buttons(key))
            else:
                self.send(text)
            alerted.append(key)
        return alerted

    def _found(self, flags: Sequence[dict[str, Any]]) -> str:
        found: list[str] = []
        for flag in flags:
            if flag["kind"] == "duplicate":
                other = self.store.get("transactions", flag["of"]) or {}
                found.append(
                    f"likely a duplicate of {fmt(policy.my_share(other))} ج "
                    f"«{other.get('note', '')}» logged minutes before"
                )
            else:
                found.append(
                    f"at least {policy.UNUSUAL_TIMES} times the usual "
                    f"{fmt(flag['usual_pt'])} ج for this note"
                )
        return "; ".join(found)

    def _take_alert(self, now: datetime) -> bool:
        limit = _cfg("ALERTS_PER_DAY")

        def take(row: dict[str, Any]) -> dict[str, int] | None:
            sent = row.get("count", 0)
            return {"count": sent + 1} if sent < limit else None

        return self.store.change("state", f"agent-alerts-{dates.local_date(now)}", take) is not None

    def on_button(self, action: str, ident: str) -> str:
        if action == "undo":
            count = self.undo_run(ident)
            return messages.UNDO_DONE.format(count=count) if count else messages.UNDO_NOTHING
        if action == "del":
            return (
                messages.ENTRY_DELETED if self.core.delete_entry(ident) else messages.UNDO_NOTHING
            )
        return ""

    def tick(self, now: datetime) -> list[str]:
        """Hourly trigger: run due periodic reports, volume checks, and scheduled follow-ups."""
        local = now.astimezone(dates.TZ)
        today = local.date().isoformat()
        week = (local.date() - timedelta(days=local.weekday())).isoformat()
        state = self.store.get("state", "agent-state")
        if not state:
            state = {
                "last_monthly": local.strftime("%Y-%m"),
                "entries_since": str(dates.epoch_ms(now)),
            }
            if local.weekday() >= WEEKLY_DAY:
                state["last_weekly"] = week
            self.store.merge("state", "agent-state", state)
        due: list[tuple[str, dict[str, str]]] = []
        if local.hour >= DAILY_HOUR:
            if state.get("last_daily") != today:
                due.append(("daily", {"last_daily": today}))
            if local.weekday() >= WEEKLY_DAY and state.get("last_weekly") != week:
                due.append(("weekly", {"last_weekly": week}))
            month = local.strftime("%Y-%m")
            if state.get("last_monthly") != month:
                due.append(("monthly", {"last_monthly": month}))
        if self._new_entries(state) >= self.every_n_entries:
            due.append(("entries", {}))
        for name, marks in due:
            self.store.merge(
                "state", "agent-state", marks | {"entries_since": str(dates.epoch_ms(now))}
            )
            self._run_job(name, now)
        ran = [name for name, _ in due]
        for row in followups.due(self.store, local):
            self.store.merge("state", row["RowKey"], {"status": "done", "ran_utc": now.isoformat()})
            job = _cfg("JOBS")["followup"].format(booked=row["due_date"], task=row["task"])
            self.run("followup", job, now)
            ran.append("followup")
        return ran

    def _new_entries(self, state: dict[str, Any], _now: datetime | None = None) -> int:
        return sum(
            1
            for row in self.store.transactions_since(int(state["entries_since"]))
            if row.get("source") != "agent" and not row.get("import_id")
        )

    def _run_job(self, name: str, now: datetime) -> None:
        final = self.run(name, _cfg("JOBS")[name], now)
        if final:
            self.store.merge("state", "insight", {"text": final[:1000], "at": now.isoformat()})
            if name in SENT_JOBS:
                self._send_limited(final, now)
        self._report_changes(now)

    def _report_changes(self, now: datetime) -> None:
        today = dates.local_date(now)
        state = self.store.get("state", "agent-state") or {}
        if state.get("last_report") == today:
            return
        yesterday = now - timedelta(days=1)
        rows = [
            row
            for row in self.store.rows("audit")
            if row.get("created_utc", "") >= yesterday.isoformat() and not row.get("undone")
        ]
        if rows:
            counts: dict[str, int] = defaultdict(int)
            for row in rows:
                counts[row["action"]] += 1
            lines = "\n".join(
                f"• {messages.AUDIT_ACTIONS.get(action, action)}: {count}"
                for action, count in counts.items()
            )
            self.send(messages.DAILY_CHANGES.format(lines=lines))
        self.store.merge("state", "agent-state", {"last_report": today})

    def _send_limited(self, text: str, now: datetime) -> bool:
        def take(row: dict[str, Any]) -> dict[str, int] | None:
            sent = row.get("count", 0)
            return {"count": sent + 1} if sent < self.max_messages else None

        if self.store.change("state", f"agent-messages-{dates.local_date(now)}", take) is None:
            return False
        self.send(text)
        return True

    def undo_run(self, run_id: str) -> int:
        return self.audit.undo(run_id)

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

    def web_inbox(self, *, now: datetime, **_: Any) -> Any:
        audit = self.store.rows("audit")
        changes: dict[str, int] = defaultdict(int)
        undone: dict[str, int] = defaultdict(int)
        for row in audit:
            changes[row["run_id"]] += 1
            undone[row["run_id"]] += 1 if row.get("undone") else 0
        runs = self.store.rows("agentruns")[:RECENT_RUNS]
        insight = self.store.get("state", "insight") or {}
        return _json(
            {
                "proposals": [
                    {
                        "id": row["RowKey"],
                        "type": row["type"],
                        "payload": json.loads(row["payload"]),
                        "reason": row["reason"],
                    }
                    for row in self.store.rows("proposals", "status eq 'open'")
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
                "notes": [
                    {"id": row["RowKey"], "text": row["text"]}
                    for row in self.store.rows("agentnotes")
                ],
                "followups": [followups.view(row) for row in followups.waiting(self.store)],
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

    def web_reject(self, key: str, **_: Any) -> Any:
        if not self.store.get("proposals", key):
            return _empty(404)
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
