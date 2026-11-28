"""Periodic agent jobs, entry flagging alerts, button actions, and outbound limits."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from datetime import datetime, timedelta
from importlib import import_module
from typing import TYPE_CHECKING, Any

from falousi import usage
from falousi.agent import followups
from falousi.agent.state import DAILY_HOUR, NEARBY_ROWS, SENT_JOBS, WEEKLY_DAY
from falousi.agent.tools import READ_TOOLS
from falousi.domain import dates, messages, policy
from falousi.domain.money import fmt


def _cfg(name: str) -> Any:
    return getattr(import_module("falousi.agent"), name)


class AgentJobsMixin:
    """Mixin for hourly scheduled jobs, entry anomaly alerts, and Telegram alert limits."""

    core: Any
    store: Any
    send: Any
    every_n_entries: int
    max_messages: int

    if TYPE_CHECKING:

        def __getattr__(self, name: str) -> Any: ...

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
