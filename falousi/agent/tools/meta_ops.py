"""Guard helpers plus bill-split, notes, follow-up, messaging, and proposal tools."""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from datetime import datetime
from typing import Any
from uuid import uuid4

from falousi.agent import followups, proposals
from falousi.domain import dates, policy
from falousi.domain.money import fmt, to_pt
from falousi.storage.store import transaction_row

ASK_FIRST = "Ask the owner first: say exactly what you will change, and change it after they agree."
MAX_UNASKED_CHANGES = 3


class Guard:
    """Ask-first guard for ambiguous or bulk chat mutations."""

    def __init__(self, store: Any, scope: str, known: Sequence[str] = ()) -> None:
        self.store = store
        self.row = f"ask-first-{scope}"
        self.lifted = bool(store.get("state", self.row))
        if self.lifted:
            store.delete("state", self.row)
        self.alone = set(known)
        self.changes = 0

    def seen(self, rows: Sequence[dict[str, Any]]) -> None:
        if len(rows) == 1:
            self.alone.add(rows[0]["RowKey"])

    def refuse(self, entry_id: str | None = None, count: int = 1) -> dict[str, str] | None:
        if self.lifted or (
            (entry_id is None or entry_id in self.alone)
            and self.changes + count <= MAX_UNASKED_CHANGES
        ):
            return None
        self.store.merge("state", self.row, {"asked": True})
        return {"error": ASK_FIRST}

    def done(self, count: int = 1, entry_id: str | None = None) -> None:
        self.changes += count
        if entry_id:
            self.alone.add(entry_id)


class _NoGuard:
    """No-op guard for autonomous jobs where changes are reviewed/undone in inbox."""

    changes = 0

    def seen(self, rows: Sequence[dict[str, Any]]) -> None:
        pass

    def refuse(self, entry_id: str | None = None, count: int = 1) -> None:
        return None

    def done(self, count: int = 1, entry_id: str | None = None) -> None:
        pass


class MetaOpsMixin:
    """Guard-aware agent write tools for splits, notes, follow-ups, messages, and proposals."""

    core: Any
    store: Any
    audit: Any
    send_limited: Callable[[str, datetime], bool]

    def _guard(self, run_id: str) -> Any:
        raise NotImplementedError

    def _names(self) -> dict[str, str]:
        raise NotImplementedError

    def _settle(
        self,
        repaid: Sequence[Any],
        owed: dict[str, int],
        row: dict[str, Any],
        group: str,
        run_id: str,
        now: datetime,
    ) -> dict[str, str]:
        accounts = {account["name"]: account for account in self.store.rows("accounts")}
        settled: dict[str, str] = {}
        for entry in repaid:
            key = self.core._person(entry.person)
            pt = owed.get(key, 0)
            if not pt:
                continue
            account = accounts.get(entry.account or "") or next(
                item for item in accounts.values() if item.get("is_default")
            )
            kind = "from_person" if pt > 0 else "to_person"
            fields = {"PartitionKey": "t"} | transaction_row(
                now,
                uuid4().hex[:8],
                offset=len(settled) + 1,
                date=row["date"],
                amount_pt=abs(pt),
                my_share_pt=0,
                shares=json.dumps([{"person": key, "pt": -pt}], ensure_ascii=False),
                kind=kind,
                note=row.get("note", ""),
                source="agent",
                channel="system",
                account=account["RowKey"],
                message_id=run_id,
                agent_run_id=run_id,
                group_id=group,
            )
            self.store.add_transactions([{k: v for k, v in fields.items() if k != "PartitionKey"}])
            self.audit.record(run_id, "transactions", fields["RowKey"], "add", None, fields, now)
            settled[key] = account["name"]
        return settled

    def _tool_SplitBill(self, args: Any, run_id: str, now: datetime) -> dict[str, Any]:
        row = self.store.get("transactions", args.id)
        if (
            not row
            or row.get("deleted")
            or row["kind"] not in ("free", "fixed")
            or not row["amount_pt"]
        ):
            return {"error": "No such spending entry, or nobody paid it from the owner's money."}
        if policy.shares_of(row):
            return {"error": "That entry is already shared. Undo that change first, or edit it."}
        if refused := self._guard(run_id).refuse(entry_id=args.id):
            return refused
        person = self.core._person
        shares = [
            {"person": person(s.person), "lines": s.lines, "amount_pt": to_pt(s.amount or 0)}
            for s in args.shares
        ]
        paid = {policy.ME: row["amount_pt"]}
        if args.paid:
            paid = {}
            for payment in args.paid:
                key = person(payment.person) if payment.person else policy.ME
                paid[key] = paid.get(key, 0) + to_pt(payment.amount)
        receipt = json.loads(row["receipt"]) if row.get("receipt") else None
        try:
            parts = policy.split_parts(
                row["amount_pt"], receipt, args.method, shares, args.include_extras
            )
            cash_out, mine, owed = policy.split_balances(parts, paid)
        except ValueError as error:
            return {
                "error": (
                    f"That split doesn't fit the entry ({error}). "
                    "Check the lines, amounts and payments."
                )
            }
        group = row.get("group_id") or uuid4().hex[:8]
        fields = {
            "amount_pt": cash_out,
            "my_share_pt": mine,
            "shares": json.dumps(
                [{"person": key, "pt": pt} for key, pt in owed.items()], ensure_ascii=False
            ),
            "group_id": group,
        }
        self.audit.write(run_id, "transactions", args.id, "split", fields, now)
        settled = self._settle(args.repaid or [], owed, row, group, run_id, now)
        self._guard(run_id).done()
        names = self._names()
        return {
            "ok": True,
            "your_part": fmt(mine),
            "left_your_account": fmt(cash_out),
            "people": [
                {
                    "name": names.get(key, key),
                    "part": fmt(parts.get(key, 0)),
                    "paid_at_counter": fmt(paid.get(key, 0)),
                }
                | ({"owes_you": fmt(pt)} if pt > 0 else {"you_owe": fmt(-pt)})
                | ({"settled_through": settled[key]} if key in settled else {})
                for key, pt in owed.items()
            ],
        }

    def _tool_WriteNote(self, args: Any, run_id: str, now: datetime) -> dict[str, Any]:
        note_id = args.id or uuid4().hex[:8]
        self.audit.write(
            run_id,
            "agentnotes",
            note_id,
            "note",
            {"text": args.text, "updated_utc": now.isoformat()},
            now,
        )
        return {"ok": True, "id": note_id}

    def _tool_DeleteNote(self, args: Any, run_id: str, now: datetime) -> dict[str, Any]:
        before = self.store.get("agentnotes", args.id)
        if not before:
            return {"error": "No such note."}
        self.store.delete("agentnotes", args.id)
        self.audit.record(run_id, "agentnotes", args.id, "note", dict(before), None, now)
        return {"ok": True}

    def _tool_FollowUps(self, _args: Any, _run: str, _now: datetime) -> dict[str, Any]:
        return {"waiting": [followups.view(row) for row in followups.waiting(self.store)]}

    def _tool_FollowUp(self, args: Any, run_id: str, now: datetime) -> dict[str, Any]:
        hour = followups.DEFAULT_HOUR if args.hour is None else args.hour
        if refused := followups.check(self.store, args.date, hour, now.astimezone(dates.TZ).date()):
            return {"error": refused}
        followup_id = uuid4().hex[:8]
        fields = {
            "due_date": args.date,
            "hour": hour,
            "task": args.task.strip(),
            "status": "pending",
            "booked_run": run_id,
            "booked_utc": now.isoformat(),
        }
        self.audit.write(run_id, "state", followups.key(followup_id), "followup", fields, now)
        return {"ok": True, "id": followup_id}

    def _tool_CancelFollowUp(self, args: Any, run_id: str, now: datetime) -> dict[str, Any]:
        row = self.store.get("state", followups.key(args.id))
        if not row or row.get("status") != "pending":
            return {"error": "No such waiting follow-up."}
        self.audit.write(
            run_id, "state", followups.key(args.id), "followup", {"status": "cancelled"}, now
        )
        return {"ok": True}

    def _tool_SendMessage(self, args: Any, _run: str, now: datetime) -> dict[str, Any]:
        if not self.send_limited(args.text, now):
            return {"error": "The daily message limit is reached. Do not try again today."}
        return {"ok": True}

    def _tool_CreateProposal(self, args: Any, run_id: str, now: datetime) -> dict[str, Any]:
        try:
            payload = proposals.check(self.core, args)
        except proposals.Refused as error:
            return {"error": str(error)}
        proposals.save(self.store, args.type, payload, args.reason, run_id, now)
        return {"ok": True}
