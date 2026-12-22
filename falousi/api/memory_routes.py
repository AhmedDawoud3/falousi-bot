"""Memory rule CRUD, dry-run test/preview, and on-demand entry suggestion routes."""

from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any
from uuid import uuid4

from falousi.api.helpers import (
    Invalid,
    Response,
    _ApiHost,
    _empty,
    _entry_sort_key,
    _json,
    _pt,
    _text,
    entry_view,
)
from falousi.domain import dates, policy
from falousi.memory.migrate import merge_missing_legacy
from falousi.memory.rules import (
    TIME_WINDOWS,
    VALID_KINDS,
    MemoryMatch,
    evaluate_memory_rules,
    new_memory_id,
)
from falousi.storage import store as store_mod
from falousi.storage.audit import Audit
from falousi.storage.parallel import run_parallel

_COND_STR = ("merchant_id", "raw_payee_pattern", "keyword", "account_id")
_ACT_STR = (
    "set_note",
    "set_merchant_id",
    "set_merchant_name",
    "set_category_id",
    "set_category_name",
    "set_person",
)
_RULE_KEYS = (
    "label",
    "enabled",
    "priority",
    *_COND_STR,
    "min_amount_pt",
    "max_amount_pt",
    "time_window",
    "day_type",
    *_ACT_STR,
    "set_kind",
)
_TOMBSTONE_KEY = "legacy_memories_deleted"
_MAX_TEST_ROWS = 300
_DAY_TYPES = ("weekday", "weekend")
_WINDOW_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d-([01]\d|2[0-3]):[0-5]\d$")


def _opt_int(val: Any, name: str = "", *, bound: bool = False) -> int | None:
    if val is None or val == "":
        return None
    if isinstance(val, bool):
        if name:
            raise Invalid(name)
        return None
    try:
        num = int(val)
    except (TypeError, ValueError) as error:
        if name:
            raise Invalid(name) from error
        return None
    if bound and not (0 <= num <= policy.MAX_STORED_PT):
        raise Invalid(name)
    return num


def _s(raw: Any, name: str, limit: int = 80) -> str:
    return "" if raw is None else _text(raw, name, limit)


def _pick(*values: Any) -> str:
    for val in values:
        text = str(val or "").strip()
        if text:
            return text[:80]
    return ""


def _enum_str(raw: Any, name: str, allowed: Any, *, lower: bool = False) -> str:
    val = _s(raw, name, 20)
    val = val.lower() if lower else val
    if not val or val in allowed:
        return val
    raise Invalid(name)


def _time_window(raw: Any) -> str:
    val = _s(raw, "time_window", 20).lower()
    if not val or val in TIME_WINDOWS or _WINDOW_RE.fullmatch(val):
        return val
    raise Invalid("time_window")


def _has_cond(rule: dict[str, Any]) -> bool:
    has_str = any(str(rule.get(k) or "").strip() for k in (*_COND_STR, "time_window", "day_type"))
    return has_str or rule.get("min_amount_pt") is not None or rule.get("max_amount_pt") is not None


def _has_act(rule: dict[str, Any]) -> bool:
    return any(str(rule.get(k) or "").strip() for k in (*_ACT_STR, "set_kind"))


def _validate_rule(data: dict[str, Any], *, require_pair: bool = True) -> dict[str, Any]:
    min_pt = _opt_int(data.get("min_amount_pt"), "min_amount_pt", bound=True)
    max_pt = _opt_int(data.get("max_amount_pt"), "max_amount_pt", bound=True)
    if min_pt is not None and max_pt is not None and min_pt > max_pt:
        raise Invalid("min_amount_pt")
    rule: dict[str, Any] = {
        "label": _s(data.get("label"), "label"),
        "enabled": bool(data.get("enabled", True)),
        "priority": _opt_int(data.get("priority", 0), "priority") or 0,
        "min_amount_pt": min_pt,
        "max_amount_pt": max_pt,
        "time_window": _time_window(data.get("time_window")),
        "day_type": _enum_str(data.get("day_type"), "day_type", _DAY_TYPES, lower=True),
        "set_kind": _enum_str(data.get("set_kind"), "set_kind", VALID_KINDS),
        **{k: _s(data.get(k), k) for k in (*_COND_STR, *_ACT_STR)},
    }
    if require_pair and not (_has_cond(rule) and _has_act(rule)):
        raise Invalid("conditions" if not _has_cond(rule) else "actions")
    return rule


def _memory_view(row: dict[str, Any]) -> dict[str, Any]:
    strs = ("label", "time_window", "day_type", "set_kind", *_COND_STR, *_ACT_STR)
    return {
        "id": row["RowKey"],
        "origin": str(row.get("origin") or "owner"),
        "enabled": bool(row.get("enabled", True)),
        "priority": int(row.get("priority") or 0),
        "hits": int(row.get("hits") or 0),
        "last_hit": str(row.get("last_hit") or ""),
        "created_utc": str(row.get("created_utc") or ""),
        "min_amount_pt": _opt_int(row.get("min_amount_pt")),
        "max_amount_pt": _opt_int(row.get("max_amount_pt")),
        **{k: str(row.get(k) or "") for k in strs},
    }


def _sort_key(row: dict[str, Any]) -> tuple[int, int, str]:
    return (-int(row.get("priority") or 0), -int(row.get("hits") or 0), str(row.get("label") or ""))


def _match_dict(match: MemoryMatch | None) -> dict[str, Any] | None:
    if match is None:
        return None
    keys = ("rule_id", "label", "reason", "specificity")
    return {k: getattr(match, k) for k in keys} | {"actions": dict(match.actions)}


def _preview_entry(data: dict[str, Any]) -> dict[str, Any]:
    raw_pt, raw_amt = data.get("amount_pt"), data.get("amount")
    if raw_pt not in (None, ""):
        amount_pt = _opt_int(raw_pt, "amount_pt", bound=True) or 0
    else:
        amount_pt = _pt(raw_amt, "amount", minimum=0) if raw_amt not in (None, "") else 0
    raw_time, note = str(data.get("time") or "").strip(), _s(data.get("note"), "note")
    return {
        "merchant": _s(data.get("merchant"), "merchant"),
        "merchant_id": _s(data.get("merchant_id"), "merchant_id"),
        "note": note,
        "raw_note": note,
        "amount_pt": amount_pt,
        "time": dates.normalize_time(raw_time) or raw_time,
        "date": str(data.get("date") or "").strip(),
        "account": _s(data.get("account"), "account"),
    }


def _read_suggestion(row: dict[str, Any], data: dict[str, Any]) -> dict[str, Any]:
    if "suggestion" in data and data["suggestion"] is not None:
        if not isinstance(data["suggestion"], dict):
            raise Invalid("suggestion")
        return data["suggestion"]
    raw = row.get("memory_suggestion")
    try:
        parsed = json.loads(raw) if isinstance(raw, str) and raw else raw
    except ValueError:
        parsed = None
    if not isinstance(parsed, dict) or not parsed:
        raise Invalid("suggestion")
    return parsed


def _suggestion_actions(sug: dict[str, Any], nodes: dict[str, Any]) -> dict[str, str]:
    cid = _pick(sug.get("category_id"))
    safe_cid = cid if (not nodes or cid in nodes) else ""
    return {
        "note": _pick(sug.get("note")),
        "merchant_id": _pick(sug.get("merchant_id")),
        "merchant_name": _pick(
            sug.get("merchant"),
            sug.get("merchant_name"),
            sug.get("merchant_name_en"),
            sug.get("merchant_name_ar"),
        ),
        "category_id": safe_cid,
        "category_name": _pick(sug.get("category"), sug.get("category_name")),
        "kind": _enum_str(sug.get("kind"), "kind", VALID_KINDS),
    }


def _rule_amount_pt(row: dict[str, Any], spec: dict[str, Any], has_target: bool) -> int | None:
    exact = _opt_int(spec.get("amount_exact_pt"))
    if exact is not None or has_target:
        return exact
    amt = _opt_int(row.get("amount_pt")) or 0
    return amt if amt > 0 else None


def _rule_from_suggestion(
    row: dict[str, Any], sug: dict[str, Any], applied: dict[str, Any]
) -> dict[str, Any] | None:
    raw_spec = sug.get("suggested_rule")
    spec: dict[str, Any] = raw_spec if isinstance(raw_spec, dict) else {}
    mid = _pick(spec.get("merchant_id"), applied.get("merchant_id"), row.get("merchant_id"))
    raw_pat = _pick(spec.get("raw_payee_pattern"), row.get("raw_note"))
    keyword = "" if (mid or raw_pat) else _pick(row.get("note"))
    exact_pt = _rule_amount_pt(row, spec, bool(mid or raw_pat or keyword))
    label = _pick(spec.get("label"), applied.get("merchant"), applied.get("note"), raw_pat, mid)
    raw_rule = {
        "label": label,
        "merchant_id": mid,
        "raw_payee_pattern": raw_pat,
        "keyword": keyword,
        "min_amount_pt": exact_pt,
        "max_amount_pt": exact_pt,
        "set_note": _pick(applied.get("note"), spec.get("set_note")),
        "set_merchant_id": _pick(applied.get("merchant_id")),
        "set_merchant_name": _pick(applied.get("merchant")),
        "set_category_id": _pick(applied.get("category_id"), spec.get("set_category_id")),
        "set_category_name": _pick(applied.get("category")),
        "set_kind": _pick(applied.get("kind"), spec.get("set_kind")),
    }
    try:
        return _validate_rule(raw_rule, require_pair=True)
    except Invalid:
        return None


class MemoryRoutesMixin(_ApiHost):
    """HTTP handlers for memory rules CRUD, test/preview, and on-demand suggestions."""

    def _tombstones(self) -> set[str]:
        row = self.store.get("state", _TOMBSTONE_KEY) or {}
        try:
            items = json.loads(row.get("ids") or "[]")
        except ValueError:
            return set()
        return {str(i) for i in items if i} if isinstance(items, list) else set()

    def _rules_and_missing(
        self, merchants: list[dict[str, Any]] | None = None
    ) -> tuple[list[Any], list[Any]]:
        tasks: dict[str, Any] = {
            "stored": lambda: self.store.rows("memories"),
            "tombstones": self._tombstones,
        }
        if merchants is None:
            tasks["merchants"] = lambda: self.store.rows("merchants")
        loaded = run_parallel(tasks)
        stored = loaded["stored"]
        merchant_rows = loaded["merchants"] if merchants is None else merchants
        suppressed = [*stored, *({"RowKey": rid} for rid in loaded["tombstones"])]
        return stored, merge_missing_legacy(suppressed, merchant_rows)

    def _save_rule(
        self, clean: dict[str, Any], now: datetime, audit: Audit | None = None, run_id: str = ""
    ) -> dict[str, Any]:
        rule_id = new_memory_id()
        fields = {k: v for k, v in clean.items() if v is not None} | {
            "origin": "owner",
            "hits": 0,
            "created_utc": now.isoformat(),
        }
        if audit is not None:
            audit.write(run_id, "memories", rule_id, "add", fields, now)
        else:
            self.store.merge("memories", rule_id, fields)
        return _memory_view(self.store.get("memories", rule_id))

    def list_memories(self, *, now: datetime, **_: Any) -> Response:
        stored, missing = self._rules_and_missing()
        if missing:
            for rule in missing:
                body = {k: v for k, v in rule.items() if k != "RowKey"}
                self.store.merge(
                    "memories",
                    str(rule["RowKey"]),
                    body | {"created_utc": now.isoformat(), "hits": 0},
                )
        return _json(
            {"memories": [_memory_view(r) for r in sorted([*stored, *missing], key=_sort_key)]}
        )

    def create_memory(self, *, body: bytes, now: datetime, **_: Any) -> Response:
        return _json({"ok": True, "memory": self._save_rule(_validate_rule(self._body(body)), now)})

    def patch_memory(self, rule_id: str, *, body: bytes, **_: Any) -> Response:
        existing = self.store.get("memories", rule_id)
        if not existing:
            return _empty(404)
        clean = _validate_rule(
            {k: existing[k] for k in _RULE_KEYS if k in existing} | self._body(body)
        )
        meta = {
            "origin": str(existing.get("origin") or "owner"),
            "hits": int(existing.get("hits") or 0),
            "last_hit": str(existing.get("last_hit") or ""),
            "created_utc": str(existing.get("created_utc") or ""),
        }
        self.store.put(
            "memories", rule_id, {k: v for k, v in clean.items() if v is not None} | meta
        )
        return _json({"ok": True, "memory": _memory_view(self.store.get("memories", rule_id))})

    def delete_memory(self, rule_id: str, *, now: datetime, **_: Any) -> Response:
        before = self.store.get("memories", rule_id)
        if not before:
            return _empty(404)
        run_id = store_mod.time_key(dates.epoch_ms(now), uuid4().hex[:8])
        self.store.delete("memories", rule_id)
        Audit(self.store).record(run_id, "memories", rule_id, "delete", dict(before), None, now)
        if rule_id.startswith("mem_leg_") or before.get("origin") == "migrated":
            ids = sorted(self._tombstones() | {rule_id})
            self.store.merge("state", _TOMBSTONE_KEY, {"ids": json.dumps(ids)})
        return _json({"ok": True, "run_id": run_id})

    def test_memory(self, *, body: bytes, **_: Any) -> Response:
        data = self._body(body)
        if data.get("rule_id"):
            found = self.store.get("memories", str(data["rule_id"]).strip())
            if not found:
                return _empty(404)
            rule = dict(found) | {"enabled": True}
        else:
            rule = _validate_rule(data, require_pair=False)
            if not _has_cond(rule):
                raise Invalid("conditions")
            rule["set_note"] = rule["set_note"] or ("" if _has_act(rule) else "__test__")
        merchants, names = self.store.rows("merchants"), self._names()
        txs = sorted(
            self.store.rows("transactions", "deleted eq false"), key=_entry_sort_key, reverse=True
        )[:_MAX_TEST_ROWS]
        hits = [entry_view(tx, names) for tx in txs if evaluate_memory_rules(tx, [rule], merchants)]
        return _json({"matches": hits, "count": len(hits)})

    def preview_memory(self, *, body: bytes, **_: Any) -> Response:
        merchants = self.store.rows("merchants")
        stored, missing = self._rules_and_missing(merchants)
        match = evaluate_memory_rules(
            _preview_entry(self._body(body)), [*stored, *missing], merchants
        )
        return _json({"match": _match_dict(match)})

    def suggest_entry(self, row_key: str, *, now: datetime, **_: Any) -> Response:
        from falousi.memory import run_memory_graph

        row = self.store.get("transactions", row_key)
        if not row or row.get("deleted"):
            return _empty(404)
        return _json(
            {
                "ok": True,
                "result": run_memory_graph(self.core, row, now=now, dry_run=True, force_ai=True),
            }
        )

    def apply_entry_suggestion(
        self, row_key: str, *, body: bytes, now: datetime, **_: Any
    ) -> Response:
        from falousi.categories import taxonomy
        from falousi.memory.nodes.apply import _build_field_changes

        row = self.store.get("transactions", row_key)
        if not row or row.get("deleted"):
            return _empty(404)
        data = self._body(body)
        sug = _read_suggestion(row, data)
        ctx = {"merchants": self.store.rows("merchants"), "nodes": taxonomy.load_nodes(self.store)}
        changes, _changed = _build_field_changes(
            _suggestion_actions(sug, ctx["nodes"]), row, {}, ctx
        )
        run_id = store_mod.time_key(dates.epoch_ms(now), uuid4().hex[:8])
        audit = Audit(self.store)
        patch = (
            changes
            | {"memory_suggestion": ""}
            | ({"memory_source": "ai_accepted"} if changes else {})
        )
        audit.write(run_id, "transactions", row_key, "edit", patch, now)
        rule_clean = (
            _rule_from_suggestion(row, sug, changes) if data.get("remember_as_rule") else None
        )
        memory_rule = self._save_rule(rule_clean, now, audit, run_id) if rule_clean else None
        return _json(
            {
                "ok": True,
                "entry": entry_view(self.store.get("transactions", row_key), self._names()),
                "run_id": run_id,
                "memory_rule": memory_rule,
            }
        )
