"""Transaction listing, filtering, CSV export, form creation, and single-row fetch."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any
from uuid import uuid4

from falousi import planner
from falousi.api.helpers import (
    FORM_KINDS,
    Invalid,
    Response,
    _ApiHost,
    _date,
    _empty,
    _entry_sort_key,
    _json,
    _month,
    _parse_receipt,
    _pt,
    _text,
    _time,
    entry_view,
)
from falousi.domain import dates, merchant_identity, policy
from falousi.storage import store as store_mod


def _merchant_row_keys(row: dict[str, Any]) -> set[str]:
    candidates = [
        row.get("RowKey") or "",
        policy.merchant_key(row.get("name") or ""),
        policy.merchant_key(row.get("name_en") or ""),
        policy.merchant_key(row.get("name_ar") or ""),
        *(policy.merchant_key(alias) or alias for alias in policy.merchant_aliases(row)),
    ]
    return {str(k) for k in candidates if k}


def _raw_row_merchant(row: dict[str, Any]) -> str:
    direct = str(row.get("merchant") or "")
    if direct:
        return direct
    rec = _parse_receipt(row.get("receipt"))
    return str(rec.get("merchant") or "") if rec else ""


def _row_matches_merchant(
    row: dict[str, Any], accepted: set[str], target_id: str, raw: str
) -> bool:
    rmid = str(row.get("merchant_id") or "").strip()
    if target_id and rmid == target_id:
        return True
    rm = _raw_row_merchant(row)
    if not accepted:
        return rm == raw
    cands = (rmid, str(row.get("merchant_key") or "").strip(), policy.merchant_key(rm))
    return any(cand in accepted for cand in cands if cand)


def _expand_canon_keys(
    all_merchants: list[dict[str, Any]],
    index: dict[str, dict[str, Any]],
    canon: dict[str, Any],
) -> set[str]:
    keys = {str(canon.get("RowKey") or "")}
    for row in all_merchants:
        if index.get(str(row.get("RowKey") or "")) is canon:
            keys.update(_merchant_row_keys(row))
    keys.discard("")
    return keys


class EntriesRoutesMixin(_ApiHost):
    """List, filter, export, create, and fetch individual ledger entries."""

    def _filter_by_category_id(
        self, rows: list[dict[str, Any]], category_id: str
    ) -> list[dict[str, Any]]:
        from falousi import taxonomy
        from falousi.categories.analytics_slices import (
            UNCATEGORIZED_ID,
            row_category_slices,
            row_touches_node,
        )

        nodes = taxonomy.load_nodes(self.store)
        if category_id == UNCATEGORIZED_ID:
            return [
                r
                for r in rows
                if any(
                    cid == UNCATEGORIZED_ID and pt != 0
                    for cid, pt in row_category_slices(r, nodes, basis="gross")
                )
                or not (r.get("category_id") or r.get("category") or "").strip()
            ]
        node = taxonomy.resolve_node(nodes, category_id)
        nid = node["id"] if node else category_id
        npath = node["canonical"] if node else ""
        ckey = policy.category_key(npath) if npath else ""
        return [
            r
            for r in rows
            if row_touches_node(r, nid, nodes) or (ckey and planner.row_in_category(r, ckey))
        ]

    @staticmethod
    def _filter_by_item(rows: list[dict[str, Any]], item: str) -> list[dict[str, Any]]:
        item_norm = policy.normalize(item)
        item_k = policy.table_key(item_norm) or item_norm
        filtered: list[dict[str, Any]] = []
        for row in rows:
            note = str(row.get("note") or row.get("category") or "")
            note_norm = policy.normalize(note)
            if note_norm == item_norm or (policy.table_key(note_norm) or note_norm) == item_k:
                filtered.append(row)
                continue
            rec = _parse_receipt(row.get("receipt"))
            if rec and any(
                policy.table_key(
                    policy.normalize(
                        ln.get("item_key") or ln.get("original") or ln.get("name") or ""
                    )
                )
                == item_k
                or policy.normalize(ln.get("name") or "") == item_norm
                or policy.normalize(ln.get("original") or "") == item_norm
                for ln in (rec.get("lines") or ())
            ):
                filtered.append(row)
        return filtered

    def _accepted_merchant_keys(self, merchant: str) -> tuple[set[str], str, str]:
        raw = merchant.strip()
        mk = policy.merchant_key(raw)
        accepted = {k for k in (raw, mk) if k}
        if "merchants" not in store_mod.PARTITIONS:
            return accepted, "", raw
        all_merchants = self.store.rows("merchants")
        index = merchant_identity.build_alias_index(all_merchants)
        canon = index.get(raw) or (index.get(mk) if mk else None)
        if canon is None:
            return accepted, "", raw
        target_id = str(canon.get("RowKey") or "")
        accepted.update(_expand_canon_keys(all_merchants, index, canon))
        return accepted, target_id, raw

    def _filter_by_merchant(
        self, rows: list[dict[str, Any]], merchant: str
    ) -> list[dict[str, Any]]:
        accepted, target_id, raw = self._accepted_merchant_keys(merchant)
        return [row for row in rows if _row_matches_merchant(row, accepted, target_id, raw)]

    def _resolve_add_merchant(self, merchant_in: str, merchant_id_in: str) -> dict[str, str]:
        if merchant_id_in:
            by_id = self.core.resolve_merchant(merchant_id_in, allow_llm=False)
            if by_id.get("row") is not None:
                fields = self.core.resolve_merchant_fields(merchant_id_in, allow_llm=False)
                return fields | {"merchant_spoken": merchant_in or merchant_id_in}
        if not merchant_in:
            return {}
        return self.core.resolve_merchant_fields(merchant_in, allow_llm=False) | {
            "merchant_spoken": merchant_in
        }

    def entries(self, *, query: dict[str, Any], now: datetime, **_: Any) -> Response:
        month = query.get("month") or dates.current_month(now)
        from_date = (query.get("from") or "").strip()
        to_date = (query.get("to") or "").strip()
        if (from_date or to_date) and "month" not in query:
            for raw_day in (from_date, to_date):
                if raw_day:
                    _date(raw_day)
                    try:
                        date.fromisoformat(raw_day)
                    except ValueError as err:
                        raise Invalid("date") from err
            rows = (
                self.store.transactions_since(dates.day_start_ms(from_date))
                if from_date
                else self.store.rows("transactions", "deleted eq false")
            )
            rows = [
                row
                for row in rows
                if (not from_date or row["date"] >= from_date)
                and (not to_date or row["date"] <= to_date)
            ]
        else:
            rows = (
                self.store.rows("transactions", "deleted eq false")
                if month == "all"
                else self.core.month_rows(_month(month))
            )
        account = (query.get("account") or "").strip()
        if account:
            rows = [row for row in rows if row.get("account") == account]
        category = (query.get("category") or "").strip()
        if category:
            ck = policy.category_key(category)
            rows = [row for row in rows if planner.row_in_category(row, ck)]
        category_id = (query.get("category_id") or "").strip()
        if category_id:
            rows = self._filter_by_category_id(rows, category_id)
        if query.get("needs_review") in ("1", "true"):
            rows = [r for r in rows if r.get("category_needs_review")]
        item = (query.get("item") or "").strip()
        if item:
            rows = self._filter_by_item(rows, item)
        merchant = (query.get("merchant") or "").strip()
        if merchant:
            rows = self._filter_by_merchant(rows, merchant)
        source = (query.get("source") or "").strip()
        if source:
            rows = [row for row in rows if row.get("source") == source]
        rows = sorted(rows, key=_entry_sort_key, reverse=True)
        names = self._names()
        return _json(
            {
                "month": month,
                "entries": [entry_view(row, names) for row in rows],
                "days": planner.day_groups(rows),
                "summary": planner.entries_summary(rows),
            }
        )

    def export_csv(self, *, query: dict[str, Any], now: datetime, **_: Any) -> Response:
        month = query.get("month") or dates.current_month(now)
        rows = (
            self.store.rows("transactions", "deleted eq false")
            if month == "all"
            else self.core.month_rows(_month(month))
        )
        from falousi.storage import export

        return Response(
            200,
            export.transactions_csv(rows),
            headers={"Content-Disposition": f'attachment; filename="falousi-{month}.csv"'},
            content_type="text/csv; charset=utf-8",
        )

    def add_entry(self, *, body: bytes, now: datetime, **_: Any) -> Response:
        data = self._body(body)
        kind = data.get("kind", "free")
        if kind not in FORM_KINDS:
            raise Invalid("kind")
        others: list[dict[str, Any]] = [
            {
                "person": _text(other.get("person"), "person", 40, True),
                "pt": _pt(other.get("amount")),
                "paid": bool(other.get("paid")),
            }
            for other in data.get("others") or []
        ]
        amount = _pt(data.get("amount"))
        if sum(int(other["pt"]) for other in others) > amount:
            raise Invalid("others")
        person = _text(data.get("person", ""), "person", 40)
        if kind in ("to_person", "from_person") and not person:
            raise Invalid("person")
        cat_input = _text(data.get("category", ""), "category", policy.CATEGORY_MAX)
        merchant_in = _text(data.get("merchant", ""), "merchant", 80)
        merchant_id_in = _text(data.get("merchant_id", ""), "merchant_id", 80)
        item = {
            "amount_pt": amount,
            "note": _text(data.get("note", ""), "note"),
            "kind": kind,
            "category": cat_input,
            "category_source": "owner" if cat_input else "",
            "goal_id": _text(data.get("goal_id", ""), "goal", 40),
            "goal": "",
            "person": person,
            "paid_by": _text(data.get("paid_by", ""), "paid_by", 40),
            "others": others,
        } | self._resolve_add_merchant(merchant_in, merchant_id_in)
        self.core._config()
        entry_date = _date(data.get("date") or dates.local_date(now))
        entry_time = _time(data.get("time") or dates.local_time(now.isoformat()))
        account = _text(data.get("account", ""), "account", 40) or self.core.default_account()
        to_account = _text(data.get("to_account", ""), "to_account", 40)
        if kind == "transfer" and (not to_account or to_account == account):
            raise Invalid("to_account")
        known = {row["RowKey"] for row in self.store.rows("accounts")}
        if account not in known or (to_account and to_account not in known):
            raise Invalid("account")
        with self.core.collecting_saved() as saved:
            result = self.core.save_form_entry(
                item,
                account,
                to_account,
                entry_date,
                _text(data.get("id", ""), "id", 64),
                now,
                time=entry_time,
            )
        return _json(result | (self._audit_saved(saved, now) if saved else {}))

    def _understood_view(self, view: dict[str, Any], rows: list[dict[str, Any]]) -> dict[str, Any]:
        accounts = {row["RowKey"]: row["name"] for row in self.core.read_accounts()}
        receipt = view.get("receipt") or {}
        items = [line.get("name", "") for line in (receipt.get("lines") or []) if line.get("name")]
        if not items and len(rows) > 1:
            items = [row.get("note", "") for row in rows if row.get("note")]
        account_id = view.get("account") or ""
        out: dict[str, Any] = {
            "amount_pt": view["amount_pt"],
            "merchant": view.get("merchant") or "",
            "items": items,
            "time": view.get("time") or "",
            "account": account_id,
            "account_name": accounts.get(account_id, account_id),
            "note": view.get("note") or "",
        }
        for key in (
            "category",
            "category_source",
            "category_rule_id",
            "category_reason",
            "memory_source",
            "memory_rule_id",
            "memory_reason",
            "memory_fields",
        ):
            val = view.get(key)
            if val:
                out[key] = val
        return out

    def _audit_saved(self, rows: list[dict[str, Any]], now: datetime) -> dict[str, Any]:
        from falousi.storage.audit import Audit

        run_id = store_mod.time_key(dates.epoch_ms(now), uuid4().hex[:8])
        audit = Audit(self.store)
        for row in rows:
            audit.record(run_id, "transactions", row["RowKey"], "add", None, row, now)
        names = self._names()
        view = entry_view(rows[0], names)
        return {
            "entry": view,
            "undo": {"run_id": run_id, "changes": len(rows)},
            "understood": self._understood_view(view, rows),
        }

    def get_entry(self, row_key: str, **_: Any) -> Response:
        row = self.store.get("transactions", row_key)
        if not row or row.get("deleted"):
            return _empty(404)
        return _json({"entry": entry_view(row, self._names())})
