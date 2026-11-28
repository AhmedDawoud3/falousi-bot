"""Guarded write tool handlers: all mutations write through the immutable audit log."""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Sequence
from datetime import date as date_cls
from datetime import datetime
from typing import Any
from uuid import uuid4

from falousi import dates, policy
from falousi.agent import followups, proposals
from falousi.money import fmt, to_pt
from falousi.store import transaction_row

ASK_FIRST = "Ask the owner first: say exactly what you will change, and change it after they agree."
MAX_UNASKED_CHANGES = 3
_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def _valid_iso_date(value: Any) -> str | None:
    if not isinstance(value, str) or not _ISO_DATE.fullmatch(value):
        return None
    try:
        return date_cls.fromisoformat(value).isoformat()
    except ValueError:
        return None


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


class WriteOpsMixin:
    core: Any
    store: Any
    audit: Any
    send_limited: Callable[[str, datetime], bool]

    def _guard(self, run_id: str) -> Any:
        raise NotImplementedError

    def _input_key(self, label: str) -> str:
        raise NotImplementedError

    def _names(self) -> dict[str, str]:
        raise NotImplementedError

    def _writer(self, run_id: str, now: datetime) -> Callable[[str, str, dict[str, Any]], None]:
        return lambda table, row, fields: self.audit.write(
            run_id, table, row, "category", fields, now
        )

    def _resolve_account(self, given: str | None) -> str | None:
        needle = (given or "").strip()
        if not needle:
            return None
        needle_low = needle.casefold()
        needle_norm = policy.normalize(needle)
        active = [row for row in self.core.read_accounts() if not row.get("archived")]
        for row in active:
            if row["RowKey"].casefold() == needle_low:
                return row["RowKey"]
        for row in active:
            name = row.get("name", "")
            if name.casefold() == needle_low or (
                needle_norm and policy.normalize(name) == needle_norm
            ):
                return row["RowKey"]
        return None

    @staticmethod
    def _apply_income_edit(row: dict[str, Any], args: Any, fields: dict[str, Any]) -> None:
        if args.amount is not None:
            eff_amount = to_pt(args.amount)
        elif row["amount_pt"] == 0 and row.get("my_share_pt"):
            eff_amount = row["my_share_pt"]
        else:
            eff_amount = row["amount_pt"]
        if args.amount is not None or row["amount_pt"] != eff_amount:
            fields["amount_pt"] = eff_amount
        if "kind" in fields or args.amount is not None:
            fields["my_share_pt"] = eff_amount
        if "kind" in fields:
            fields |= {
                "category": "",
                "category_source": "",
                "goal_id": "",
                "refund_of": "",
                "to_account": "",
                "shares": "",
            }
        elif args.category is not None:
            fields |= {"category": "", "category_source": ""}

    def _apply_edit_kind_and_amount(
        self,
        row: dict[str, Any],
        args: Any,
        fields: dict[str, Any],
        run_id: str,
        now: datetime,
    ) -> str | None:
        if args.kind is not None and args.kind != row["kind"]:
            if row["kind"] in ("to_person", "from_person"):
                return "Can't change kind of a person transfer."
            fields["kind"] = args.kind
        eff_kind = args.kind or row["kind"]
        if eff_kind == "income":
            self._apply_income_edit(row, args, fields)
            return None
        if args.amount is not None:
            corrected = policy.corrected_fields(row, to_pt(args.amount))
            if corrected is None:
                return "Other people's parts no longer fit in that amount."
            fields |= corrected
        if args.category is not None:
            fields["category"] = self.core.category(args.category, self._writer(run_id, now))
        if "kind" in fields:
            for key in ("goal_id", "refund_of", "to_account"):
                if row.get(key):
                    fields[key] = ""
        return None

    def _edit_fields(
        self,
        row: dict[str, Any],
        args: Any,
        run_id: str,
        now: datetime,
    ) -> tuple[dict[str, Any] | None, str | None]:
        fields: dict[str, Any] = {}
        if args.date is not None:
            valid_date = _valid_iso_date(args.date)
            if not valid_date:
                return None, "Invalid date; use YYYY-MM-DD."
            fields["date"] = valid_date
        if args.account is not None:
            resolved_acc = self._resolve_account(args.account)
            if not resolved_acc:
                return None, f"Unknown account: {args.account}."
            fields["account"] = resolved_acc
        if args.note is not None:
            fields["note"] = args.note
        err = self._apply_edit_kind_and_amount(row, args, fields, run_id, now)
        if err:
            return None, err
        return fields, None

    def _tool_AddTransaction(self, args: Any, run_id: str, now: datetime) -> dict[str, Any]:
        if args.date is not None:
            entry_date = _valid_iso_date(args.date)
            if not entry_date:
                return {"error": "Invalid date; use YYYY-MM-DD."}
        else:
            entry_date = dates.local_date(now)
        if args.account is not None:
            account = self._resolve_account(args.account)
            if not account:
                return {"error": f"Unknown account: {args.account}."}
        else:
            account = self.core.default_account()
        guard = self._guard(run_id)
        if refused := guard.refuse():
            return refused
        category = (
            ""
            if args.kind == "income"
            else self.core.category(args.category, self._writer(run_id, now))
        )
        fields = {"PartitionKey": "t"} | transaction_row(
            now,
            uuid4().hex[:8],
            date=entry_date,
            amount_pt=to_pt(args.amount),
            my_share_pt=to_pt(args.amount),
            kind=args.kind,
            category=category,
            note=args.note,
            source="agent",
            channel="system",
            account=account,
            message_id=run_id,
            agent_run_id=run_id,
        )
        key = fields["RowKey"]
        self.store.add_transactions(
            [{k: v for k, v in fields.items() if k != "PartitionKey"}]
        )
        self.audit.record(run_id, "transactions", key, "add", None, fields, now)
        guard.done(entry_id=key)
        return {"ok": True, "id": key}

    def _tool_EditTransaction(self, args: Any, run_id: str, now: datetime) -> dict[str, Any]:
        row = self.store.get("transactions", args.id)
        if not row or row.get("deleted"):
            return {"error": "No such entry."}
        if refused := self._guard(run_id).refuse(entry_id=args.id):
            return refused
        fields, err = self._edit_fields(row, args, run_id, now)
        if err:
            return {"error": err}
        self.audit.write(run_id, "transactions", args.id, "edit", fields, now)
        self._guard(run_id).done()
        return {"ok": True}

    def _tool_DeleteTransaction(self, args: Any, run_id: str, now: datetime) -> dict[str, Any]:
        row = self.store.get("transactions", args.id)
        if not row:
            return {"error": "No such entry."}
        if refused := self._guard(run_id).refuse(entry_id=args.id):
            return refused
        self.audit.write(run_id, "transactions", args.id, "delete", {"deleted": True}, now)
        self._guard(run_id).done()
        return {"ok": True}

    def _tool_MergeCategories(self, args: Any, run_id: str, now: datetime) -> dict[str, Any]:
        source = self._input_key(args.from_label)
        target = policy.category_key(policy.category_path(args.to_label))
        if not source or not target or policy.in_category(args.to_label, source):
            return {"error": "Those categories can't be merged."}
        moving = [
            row
            for row in self.store.rows("transactions", "deleted eq false")
            if policy.in_category(row.get("category", ""), source)
        ]
        if refused := self._guard(run_id).refuse(count=len(moving)):
            return refused
        moved, to_path = self.core.merge_category(self.audit, run_id, source, args.to_label, now)
        self._guard(run_id).done(moved)
        return {"ok": True, "moved": moved, "into": to_path}

    def _tool_RestructureCategories(self, args: Any, run_id: str, now: datetime) -> dict[str, Any]:
        from falousi.categories import apply_category_command, preview_category_command

        preview = preview_category_command(self.core, args.instruction, now=now)
        if not preview.get("operations"):
            return {"error": "Could not resolve any category operation from that instruction."}
        if refused := self._guard(run_id).refuse(count=max(1, preview.get("affected_entries", 0))):
            return refused
        res = apply_category_command(self.core, preview["operations"], now=now)
        self._guard(run_id).done(max(1, preview.get("affected_entries", 0)))
        return {"ok": True, "summary": preview.get("summary", ""), **res}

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
            self.store.add_transactions(
                [{k: v for k, v in fields.items() if k != "PartitionKey"}]
            )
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
