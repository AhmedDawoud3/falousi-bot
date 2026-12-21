"""Coach & chat agent service: runs LangGraph tool sessions, threads, and proposals."""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from datetime import datetime, timedelta
from typing import Any
from uuid import uuid4

from falousi import trace, usage
from falousi.agent import proposals, threads
from falousi.agent.graph import run_agent_graph
from falousi.agent.jobs import AgentJobsMixin, _cfg
from falousi.agent.nodes.context import render_chat_guide, summarize_chat, title_thread
from falousi.agent.state import (
    CHAT_TURNS,
    RECEIPT_MINUTES,
    SUMMARY_MESSAGES,
    SUMMARY_OVERLAP,
    WHERE,
)
from falousi.agent.tools import CHAT_TOOLS, INCOME_TOOLS, Guard, Toolbox
from falousi.agent.web_handlers import AgentWebMixin, _body_json
from falousi.domain import dates, messages
from falousi.domain.money import fmt
from falousi.storage.audit import Audit
from falousi.storage.store import time_key


class Agent(AgentJobsMixin, AgentWebMixin):
    """Stateful Coach agent orchestrating LangGraph chat, proposals, jobs, and web handlers."""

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
                with trace.step("title_thread", "model", input=text[:600]) as sp:
                    generated = title_thread(self.client, self.deployment, text, self._spent(now))
                    sp.output = generated
                title = generated or text[: threads.TITLE_CHARS]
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
            with trace.step("summarize_chat", "model", input={"turns": len(turns)}) as sp:
                summary = summarize_chat(
                    self.client, self.deployment, row.get("summary", ""), turns, self._spent(now)
                )
                sp.output = summary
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

    def undo_run(self, run_id: str) -> int:
        return self.audit.undo(run_id)


__all__ = ["Agent", "_body_json", "_cfg"]
