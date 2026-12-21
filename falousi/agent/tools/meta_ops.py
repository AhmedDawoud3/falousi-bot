"""Guard helpers plus bill-split, notes, follow-up, messaging, and proposal tools."""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Sequence
from datetime import datetime
from typing import Any
from uuid import uuid4

from falousi.agent import followups, proposals
from falousi.categories import taxonomy
from falousi.domain import dates, merchant_identity, policy
from falousi.domain.money import fmt, to_pt
from falousi.memory.rules import TIME_WINDOWS, new_memory_id
from falousi.storage.store import transaction_row

ASK_FIRST = "Ask the owner first: say exactly what you will change, and change it after they agree."
MAX_UNASKED_CHANGES = 3
MEMORIES_LIMIT = 50
_WINDOW_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d-([01]\d|2[0-3]):[0-5]\d$")


def _first_text(*values: Any) -> str:
    for val in values:
        text = str(val or "").strip()
        if text:
            return text[:80]
    return ""


def _memory_item(row: dict[str, Any]) -> dict[str, Any]:
    strs = (
        "label",
        "merchant_id",
        "raw_payee_pattern",
        "keyword",
        "time_window",
        "day_type",
        "set_note",
        "set_merchant_name",
        "set_category_name",
        "set_kind",
    )
    return {
        "id": row["RowKey"],
        "enabled": bool(row.get("enabled", True)),
        "priority": int(row.get("priority") or 0),
        "hits": int(row.get("hits") or 0),
        "min_amount_pt": row.get("min_amount_pt"),
        "max_amount_pt": row.get("max_amount_pt"),
        **{k: str(row.get(k) or "") for k in strs},
    }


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

    def _tool_ListMemories(self, _args: Any, _run: str, _now: datetime) -> dict[str, Any]:
        rows = sorted(
            self.store.rows("memories"),
            key=lambda r: (
                -int(r.get("priority") or 0),
                -int(r.get("hits") or 0),
                str(r.get("label") or ""),
            ),
        )
        return {"memories": [_memory_item(r) for r in rows[:MEMORIES_LIMIT]]}

    def _resolve_rule_targets(self, args: Any) -> dict[str, str]:
        keys = (
            "merchant_id",
            "set_merchant_id",
            "set_merchant_name",
            "set_category_id",
            "set_category_name",
        )
        out = dict.fromkeys(keys, "")
        if args.merchant:
            hit = self.core.resolve_merchant(args.merchant, allow_llm=False)
            out["merchant_id"] = _first_text(hit.get("merchant_id"), hit.get("key"))
        if args.set_merchant:
            hit = self.core.resolve_merchant(args.set_merchant, allow_llm=False)
            row = hit.get("row")
            out["set_merchant_id"] = _first_text(hit.get("merchant_id"))
            display = merchant_identity.merchant_display_name(row) if row else ""
            out["set_merchant_name"] = _first_text(display, args.set_merchant)
        if args.set_category:
            node = taxonomy.resolve_node(taxonomy.load_nodes(self.store), args.set_category)
            out["set_category_id"] = str(node["id"]) if node else ""
            out["set_category_name"] = _first_text(node["canonical"] if node else args.set_category)
        return out

    def _resolve_rule_amounts(self, args: Any) -> tuple[int | None, int | None, str | None]:
        if args.amount_egp is not None:
            pt = to_pt(args.amount_egp)
            return pt, pt, None
        min_pt = to_pt(args.min_amount_egp) if args.min_amount_egp is not None else None
        max_pt = to_pt(args.max_amount_egp) if args.max_amount_egp is not None else None
        if min_pt is not None and max_pt is not None and min_pt > max_pt:
            return None, None, "min_amount_egp must not exceed max_amount_egp."
        return min_pt, max_pt, None

    def _build_remember_fields(self, args: Any, now: datetime) -> tuple[dict[str, Any], str | None]:
        min_pt, max_pt, err = self._resolve_rule_amounts(args)
        if err:
            return {}, err
        window = _first_text(args.time_window).lower()
        if window and window not in TIME_WINDOWS and not _WINDOW_RE.fullmatch(window):
            return {}, "Invalid time_window."
        targets = self._resolve_rule_targets(args)
        conds = {
            "merchant_id": targets["merchant_id"],
            "raw_payee_pattern": _first_text(args.raw_payee_pattern),
            "keyword": _first_text(args.keyword),
            "time_window": window,
            "day_type": _first_text(args.day_type).lower(),
        }
        acts = {
            "set_note": _first_text(args.set_note),
            "set_merchant_id": targets["set_merchant_id"],
            "set_merchant_name": targets["set_merchant_name"],
            "set_category_id": targets["set_category_id"],
            "set_category_name": targets["set_category_name"],
            "set_kind": _first_text(args.set_kind),
        }
        if not any((*conds.values(), min_pt is not None, max_pt is not None)):
            return {}, "Provide at least one condition."
        if not any(acts.values()):
            return {}, "Provide at least one action."
        label = _first_text(
            args.label,
            acts["set_merchant_name"],
            acts["set_note"],
            conds["raw_payee_pattern"],
            args.merchant,
            conds["keyword"],
        )
        raw = (
            conds
            | acts
            | {
                "label": label,
                "origin": "agent",
                "enabled": True,
                "priority": 0,
                "hits": 0,
                "created_utc": now.isoformat(),
                "min_amount_pt": min_pt,
                "max_amount_pt": max_pt,
            }
        )
        return {k: v for k, v in raw.items() if v is not None}, None

    def _tool_RememberRule(self, args: Any, run_id: str, now: datetime) -> dict[str, Any]:
        fields, err = self._build_remember_fields(args, now)
        if err:
            return {"error": err}
        rule_id = new_memory_id()
        self.store.merge("memories", rule_id, fields)
        self.audit.record(run_id, "memories", rule_id, "memory", None, fields, now)
        self._guard(run_id).done()
        return {"ok": True, "id": rule_id, "label": fields["label"]}

    def _tool_ForgetMemory(self, args: Any, run_id: str, now: datetime) -> dict[str, Any]:
        before = self.store.get("memories", args.id)
        if not before:
            return {"error": "No such memory rule."}
        self.store.delete("memories", args.id)
        self.audit.record(run_id, "memories", args.id, "memory", dict(before), None, now)
        self._guard(run_id).done()
        return {"ok": True, "id": args.id}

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
