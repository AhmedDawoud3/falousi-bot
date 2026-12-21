"""Unit tests for the LangGraph entry memory enrichment workflow."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from jinja2 import UndefinedError

import falousi.memory as memory_pkg
from falousi import trace
from falousi.llm import prompts as llm_prompts
from falousi.memory.graph import run_memory_graph
from falousi.memory.nodes import apply as apply_node
from falousi.memory.nodes import gather as gather_node
from falousi.memory.nodes import retrieve as retrieve_node
from falousi.memory.nodes import suggest as suggest_node
from falousi.memory.schemas import MemorySuggestionOutput, SuggestedRuleSpec
from falousi.memory.state import MAX_VERIFY_RETRIES, MemoryState
from falousi.storage.store import PARTITIONS

NOW = datetime(2026, 12, 21, 14, 0, tzinfo=UTC)
PROMPTS_DIR = Path(__file__).resolve().parents[2] / "falousi" / "memory" / "prompts"


class _FakeStore:
    def __init__(self, initial: dict[str, dict[str, dict[str, Any]]] | None = None) -> None:
        self.data: dict[str, dict[str, dict[str, Any]]] = {
            k: {rk: dict(row) for rk, row in v.items()} for k, v in (initial or {}).items()
        }
        self.tables: dict[str, Any] = {name: object() for name in self.data}
        self.writes: list[tuple[str, str, dict[str, Any]]] = []

    def rows(self, table: str, _flt: str | None = None) -> list[dict[str, Any]]:
        rows = [dict(r) for r in self.data.get(table, {}).values()]
        if _flt == "deleted eq false":
            return [r for r in rows if not r.get("deleted")]
        return rows

    def get(self, table: str, row_key: str) -> dict[str, Any] | None:
        row = self.data.get(table, {}).get(row_key)
        return dict(row) if row is not None else None

    def merge(self, table: str, row_key: str, fields: dict[str, Any]) -> None:
        self.writes.append((table, row_key, dict(fields)))
        trace.write(table, row_key, "merge", fields)
        bucket = self.data.setdefault(table, {})
        existing = bucket.setdefault(row_key, {"RowKey": row_key})
        existing.update(fields)


class _MemSink:
    SLOW_SAVE_MS = 10_000.0
    last_save_ms = 0.0

    def __init__(self) -> None:
        self.saved: list[Any] = []

    def save(self, traced: Any) -> float:
        self.saved.append(traced)
        return 0.1


def _core(
    store: _FakeStore,
    *,
    suggest_memory: Any = None,
    examples: list[str] | None = None,
) -> Any:
    return SimpleNamespace(
        store=store,
        _suggest_memory=suggest_memory,
        examples=lambda _q, only_matching=False: list(examples or []),
    )


def _cat_row(cid: str, name_en: str, name_ar: str) -> dict[str, Any]:
    return {
        "RowKey": cid,
        "id": cid,
        "name_en": name_en,
        "name_ar": name_ar,
        "canonical": name_ar,
        "canonical_en": name_en,
        "parent_id": "",
    }


def _merchant_row(mid: str, name_en: str, name_ar: str, **extra: Any) -> dict[str, Any]:
    return {
        "RowKey": mid,
        "name": name_en,
        "name_en": name_en,
        "name_ar": name_ar,
        "aliases": json.dumps([name_en.lower(), name_ar]),
        **extra,
    }


def test_lazy_exports_include_graph_and_suggester():
    assert memory_pkg.run_memory_graph is run_memory_graph
    assert memory_pkg.llm_suggest_memory is suggest_node.llm_suggest_memory


def test_suggest_entry_prompt_renders_with_strict_undefined():
    rendered = llm_prompts.render_prompt(
        PROMPTS_DIR,
        "suggest_entry",
        entry_json='{"note":"FAWRY*ORANGE"}',
        similar_entries_json="[]",
        examples=["Orange -> Bills"],
        violations=["unknown category_id: bad"],
    )
    assert "<entry>" in rendered
    assert "<similar_entries>" in rendered
    assert "<examples>" in rendered
    assert "Orange -> Bills" in rendered
    assert "<critique_feedback>" in rendered
    assert "unknown category_id: bad" in rendered

    minimal = llm_prompts.render_prompt(
        PROMPTS_DIR,
        "suggest_entry",
        entry_json="{}",
        similar_entries_json="[]",
        examples=[],
        violations=[],
    )
    assert "\n<examples>\n" not in minimal
    assert "\n<critique_feedback>\n" not in minimal

    with pytest.raises(UndefinedError):
        llm_prompts.render_prompt(PROMPTS_DIR, "suggest_entry", entry_json="{}")


def test_llm_suggest_memory_wrapper_and_failure_fallback():
    captured: list[dict[str, Any]] = []
    usages: list[Any] = []
    parsed_obj = MemorySuggestionOutput(
        note="شحن اورنج",
        merchant_id="mer_1111aaaa",
        category_id="cat_bills",
        kind="fixed",
        confidence=0.92,
        reasoning="Matches past recharge",
        evidence_ids=["tx_old"],
        suggested_rule=SuggestedRuleSpec(label="Orange", set_note="شحن اورنج"),
    )

    class _OkCompletions:
        def parse(self, **kwargs: Any) -> Any:
            captured.append(kwargs)
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        finish_reason="stop",
                        message=SimpleNamespace(parsed=parsed_obj, refusal=None),
                    )
                ],
                usage=SimpleNamespace(prompt_tokens=10, completion_tokens=5),
            )

    client = SimpleNamespace(chat=SimpleNamespace(completions=_OkCompletions()))
    out = suggest_node.llm_suggest_memory(
        client,
        "gpt-5-mini",
        {"entry": {"note": "FAWRY*ORANGE"}, "violations": ["retry me"]},
        usages.append,
    )
    assert out is not None
    assert out["note"] == "شحن اورنج"
    assert out["suggested_rule"]["label"] == "Orange"
    assert len(usages) == 1
    assert "<critique_feedback>" in captured[0]["messages"][0]["content"]

    class _FailCompletions:
        def parse(self, **_kwargs: Any) -> Any:
            raise RuntimeError("boom")

    bad_client = SimpleNamespace(chat=SimpleNamespace(completions=_FailCompletions()))
    assert suggest_node.llm_suggest_memory(bad_client, "gpt-5-mini", {}) is None


def test_explicit_rule_short_circuits_and_preserves_owner_note(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setitem(PARTITIONS, "memories", "mm")
    llm_calls: list[dict[str, Any]] = []
    sink = _MemSink()
    store = _FakeStore(
        {
            "merchants": {"mer_1111aaaa": _merchant_row("mer_1111aaaa", "Orange", "اورنج")},
            "categories": {"cat_bills": _cat_row("cat_bills", "Bills", "فواتير")},
            "memories": {
                "mem_orange": {
                    "RowKey": "mem_orange",
                    "enabled": True,
                    "label": "Orange monthly",
                    "merchant_id": "mer_1111aaaa",
                    "set_note": "شحن خط",
                    "set_category_id": "cat_bills",
                    "set_kind": "fixed",
                    "hits": 2,
                }
            },
            "transactions": {
                "tx_1": {
                    "RowKey": "tx_1",
                    "note": "فاتورة الخط الأرضي",
                    "merchant": "Orange",
                    "merchant_id": "mer_1111aaaa",
                    "amount_pt": 15000,
                    "kind": "free",
                    "date": "2026-12-21",
                    "time": "14:00",
                    "deleted": False,
                }
            },
        }
    )
    core = _core(store, suggest_memory=lambda p: llm_calls.append(p))
    row = store.get("transactions", "tx_1")
    assert row is not None
    with trace.request(sink, "job", "memory", input="tx_1"):
        res = run_memory_graph(core, row, now=NOW)

    assert llm_calls == []
    assert res["applied"] is True
    assert res["source"] == "rule"
    assert res["rule_id"] == "mem_orange"
    assert res["confidence"] == 1.0
    assert res["execution"] == ["gather_signals", "match_memories", "apply_or_propose"]
    assert "note" not in res["changes"]
    assert res["changes"]["category_id"] == "cat_bills"
    assert res["changes"]["memory_source"] == "rule"
    mem_row = store.get("memories", "mem_orange")
    assert mem_row is not None
    assert mem_row["hits"] == 3
    assert mem_row["last_hit"] == NOW.isoformat()
    graph_span = next(c for c in sink.saved[0].root.children if c.kind == "graph")
    assert graph_span.name == "memory_graph"
    assert graph_span.fields["graph"]["execution"] == res["execution"]


def test_raw_bank_label_ai_auto_apply_preserves_raw_note():
    store = _FakeStore(
        {
            "merchants": {"mer_1111aaaa": _merchant_row("mer_1111aaaa", "Orange", "اورنج")},
            "categories": {"cat_bills": _cat_row("cat_bills", "Bills", "فواتير")},
            "transactions": {
                "tx_bank": {
                    "RowKey": "tx_bank",
                    "note": "FAWRY*ORANGE EG",
                    "amount_pt": 10000,
                    "kind": "free",
                    "date": "2026-12-21",
                    "time": "10:00",
                    "deleted": False,
                },
                "tx_hist": {
                    "RowKey": "tx_hist",
                    "note": "شحن اورنج",
                    "raw_note": "FAWRY*ORANGE EG",
                    "merchant_id": "mer_1111aaaa",
                    "category_id": "cat_bills",
                    "amount_pt": 10200,
                    "kind": "free",
                    "date": "2026-11-21",
                    "time": "10:15",
                    "deleted": False,
                },
            },
        }
    )
    seen: list[dict[str, Any]] = []

    def suggester(payload: dict[str, Any]) -> dict[str, Any]:
        seen.append(payload)
        return {
            "note": "شحن اورنج",
            "merchant_id": "mer_1111aaaa",
            "category_id": "cat_bills",
            "kind": "fixed",
            "confidence": 0.91,
            "reasoning": "Matched past Fawry Orange recharge",
            "evidence_ids": ["tx_hist"],
        }

    row = store.get("transactions", "tx_bank")
    assert row is not None
    res = run_memory_graph(
        _core(store, suggest_memory=suggester, examples=["Orange"]), row, now=NOW
    )
    assert res["applied"] is True
    assert res["source"] == "ai_auto"
    assert res["confidence"] == 0.91
    assert seen[0]["similar_entries"][0]["row_key"] == "tx_hist"
    saved = store.get("transactions", "tx_bank")
    assert saved is not None
    assert saved["note"] == "شحن اورنج"
    assert saved["raw_note"] == "FAWRY*ORANGE EG"
    assert saved["memory_source"] == "ai_auto"
    assert json.loads(saved["memory_fields"]) == [
        "category",
        "category_id",
        "kind",
        "merchant",
        "merchant_id",
        "note",
    ]
    assert saved["memory_suggestion"] == ""


def test_verify_retries_once_then_downgrades_owner_note_and_invalid_fields():
    store = _FakeStore(
        {
            "merchants": {"mer_1111aaaa": _merchant_row("mer_1111aaaa", "Starbucks", "ستاربكس")},
            "categories": {"cat_coffee": _cat_row("cat_coffee", "Coffee", "قهوة")},
            "transactions": {
                "tx_owner": {
                    "RowKey": "tx_owner",
                    "note": "قهوة مع عمر",
                    "amount_pt": 8500,
                    "kind": "free",
                    "date": "2026-12-21",
                    "time": "18:00",
                    "deleted": False,
                }
            },
        }
    )
    attempts: list[dict[str, Any]] = []

    def stubborn_bad(payload: dict[str, Any]) -> dict[str, Any]:
        attempts.append(payload)
        return {
            "note": "كافيه",
            "merchant_id": "mer_ghost",
            "category_id": "cat_missing",
            "kind": "bogus_kind",
            "confidence": 0.95,
            "reasoning": "Guess",
        }

    row = store.get("transactions", "tx_owner")
    assert row is not None
    res = run_memory_graph(_core(store, suggest_memory=stubborn_bad), row, now=NOW)
    assert len(attempts) == MAX_VERIFY_RETRIES + 1
    assert "cannot overwrite owner-written note" in attempts[1]["violations"]
    assert res["applied"] is False
    assert res["source"] == "none"
    assert res["suggestion"]["note"] == ""
    assert res["suggestion"]["merchant_id"] == ""
    assert res["suggestion"]["category_id"] == ""
    assert res["suggestion"]["kind"] == ""
    saved = store.get("transactions", "tx_owner")
    assert saved is not None
    assert saved["note"] == "قهوة مع عمر"

    mixed_attempts: list[dict[str, Any]] = []

    def mixed_bad(payload: dict[str, Any]) -> dict[str, Any]:
        mixed_attempts.append(payload)
        return {
            "note": "كافيه",
            "merchant_id": "mer_ghost",
            "category_id": "cat_coffee",
            "kind": "bogus_kind",
            "confidence": 0.95,
            "reasoning": "Partial match",
        }

    res_mixed = run_memory_graph(_core(store, suggest_memory=mixed_bad), row, now=NOW)
    assert len(mixed_attempts) == MAX_VERIFY_RETRIES + 1
    assert res_mixed["applied"] is False
    assert res_mixed["source"] == "ai_suggested"
    assert res_mixed["suggestion"]["note"] == ""
    assert res_mixed["suggestion"]["merchant_id"] == ""
    assert res_mixed["suggestion"]["category_id"] == "cat_coffee"
    assert res_mixed["suggestion"]["kind"] == ""
    assert set(res_mixed["changes"]) == {
        "memory_suggestion",
        "memory_source",
        "memory_confidence",
        "memory_reason",
    }


def test_owner_note_with_category_only_suggestion_stays_non_destructive():
    store = _FakeStore(
        {
            "categories": {"cat_coffee": _cat_row("cat_coffee", "Coffee", "قهوة")},
            "transactions": {
                "tx_cat": {
                    "RowKey": "tx_cat",
                    "note": "قهوة مع عمر",
                    "amount_pt": 8500,
                    "kind": "free",
                    "date": "2026-12-21",
                    "time": "18:00",
                    "deleted": False,
                }
            },
        }
    )

    def cat_only(_payload: dict[str, Any]) -> dict[str, Any]:
        return {"category_id": "cat_coffee", "confidence": 0.95, "reasoning": "Looks like coffee"}

    row = store.get("transactions", "tx_cat")
    assert row is not None
    res = run_memory_graph(_core(store, suggest_memory=cat_only), row, now=NOW)
    assert res["applied"] is False
    assert res["source"] == "ai_suggested"
    saved = store.get("transactions", "tx_cat")
    assert saved is not None
    assert not saved.get("category_id")
    assert saved["note"] == "قهوة مع عمر"
    assert json.loads(saved["memory_suggestion"])["category_id"] == "cat_coffee"


def test_dry_run_performs_zero_writes_and_returns_changes(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setitem(PARTITIONS, "memories", "mm")
    store = _FakeStore(
        {
            "merchants": {
                "mer_legacy": _merchant_row(
                    "mer_legacy",
                    "Netflix",
                    "نتفلكس",
                    rule_mode="fixed",
                    category="Subscriptions",
                    default_note="Monthly plan",
                    default_kind="fixed",
                )
            },
            "categories": {"cat_sub": _cat_row("cat_sub", "Subscriptions", "اشتراكات")},
            "memories": {},
            "transactions": {
                "tx_dry": {
                    "RowKey": "tx_dry",
                    "note": "",
                    "merchant": "Netflix",
                    "amount_pt": 12000,
                    "kind": "free",
                    "date": "2026-12-21",
                    "time": "09:00",
                    "deleted": False,
                }
            },
        }
    )
    row = store.get("transactions", "tx_dry")
    assert row is not None
    res = run_memory_graph(_core(store), row, now=NOW, dry_run=True)
    assert store.writes == []
    assert res["applied"] is True
    assert res["source"] == "rule"
    assert res["changes"]["note"] == "Monthly plan"
    assert res["changes"]["category_id"] == "cat_sub"
    assert res["changes"]["kind"] == "fixed"


def test_retrieve_similar_ranks_caps_at_ten_and_skips_deleted():
    txs = [
        {"RowKey": "tx_self", "merchant_id": "mer_1", "amount_pt": 1000, "deleted": False},
        {"RowKey": "tx_del", "merchant_id": "mer_1", "amount_pt": 1000, "deleted": True},
        {
            "RowKey": "tx_best",
            "merchant_id": "mer_1",
            "merchant_key": "cafe",
            "raw_note": "POS CAFE",
            "amount_pt": 1100,
            "time": "08:00",
            "deleted": False,
        },
        *[
            {"RowKey": f"tx_{i:02d}", "time": "08:30", "amount_pt": 9999, "deleted": False}
            for i in range(12)
        ],
    ]
    state: MemoryState = {
        "row": {
            "RowKey": "tx_self",
            "note": "POS CAFE",
            "merchant": "Cafe",
            "merchant_id": "mer_1",
            "amount_pt": 1000,
            "time": "08:15",
            "date": "2026-12-21",
        },
        "ctx": {"merchants": [], "transactions": txs, "examples": ["tip"]},
        "execution": [],
    }
    gathered = gather_node.gather_signals(state)
    assert gathered["signals"]["is_raw_bank"] is True
    assert gathered["signals"]["owner_has_note"] is False
    state.update(gathered)
    retrieved = retrieve_node.retrieve_similar(state)
    entries = retrieved["evidence"]["similar_entries"]
    assert len(entries) == 10
    assert entries[0]["row_key"] == "tx_best"
    assert all(e["row_key"] not in {"tx_self", "tx_del"} for e in entries)


def test_cap_missing_suggester_and_force_ai(monkeypatch: pytest.MonkeyPatch):
    store = _FakeStore(
        {
            "merchants": {
                "mer_1": _merchant_row(
                    "mer_1",
                    "Carrefour",
                    "كارفور",
                    rule_mode="fixed",
                    category="Groceries",
                    default_note="Groceries",
                )
            },
            "categories": {"cat_g": _cat_row("cat_g", "Groceries", "بقالة")},
            "transactions": {
                "tx_1": {
                    "RowKey": "tx_1",
                    "note": "",
                    "merchant": "Carrefour",
                    "amount_pt": 5000,
                    "kind": "free",
                    "date": "2026-12-21",
                    "time": "12:00",
                    "deleted": False,
                }
            },
        }
    )
    row = store.get("transactions", "tx_1")
    assert row is not None

    monkeypatch.setattr(suggest_node.usage, "over_cap", lambda _s, _n: True)
    capped = run_memory_graph(_core(store), row, now=NOW, force_ai=True)
    assert capped["applied"] is False
    assert capped["error"] == "ai_cap_reached"

    monkeypatch.setattr(suggest_node.usage, "over_cap", lambda _s, _n: False)
    missing = run_memory_graph(_core(store, suggest_memory=None), row, now=NOW, force_ai=True)
    assert missing["applied"] is False
    assert missing["source"] == "none"
    assert "suggest_fields" in missing["execution"]

    called: list[bool] = []
    forced = run_memory_graph(
        _core(
            store,
            suggest_memory=lambda _p: called.append(True) or {"note": "تسوق", "confidence": 0.6},
        ),
        row,
        now=NOW,
        force_ai=True,
    )
    assert called == [True]
    assert forced["source"] == "ai_suggested"


def test_apply_partial_rule_fallback_when_no_ai_suggestion():
    store = _FakeStore(
        {
            "categories": {"cat_b": _cat_row("cat_b", "Bills", "فواتير")},
            "transactions": {
                "tx_p": {
                    "RowKey": "tx_p",
                    "note": "FAWRY*WATER",
                    "amount_pt": 5000,
                    "kind": "free",
                    "deleted": False,
                }
            },
        }
    )
    row = store.get("transactions", "tx_p")
    assert row is not None
    state: MemoryState = {
        "ctx": {"core": _core(store), "now": NOW, "dry_run": False, "merchants": [], "nodes": {}},
        "row": row,
        "signals": {"owner_has_note": False},
        "rule_match": {
            "rule_id": "mem_part",
            "reason": "raw_payee",
            "full_hit": False,
            "actions": {"category_name": "Bills"},
        },
        "suggestion": {"reasoning": "no suggester"},
        "verdict": "suggest",
        "execution": [],
    }
    out = apply_node.apply_or_propose(state)
    assert out["result"]["applied"] is True
    assert out["result"]["source"] == "rule"
    assert out["result"]["changes"]["category"] == "Bills"
