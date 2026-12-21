"""Focused tests for Slice 3.3 memory wiring, fast-path rules, v2 gate, and transparency."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import httpx
from helpers import Bot, add
from test_web import Client

from falousi import trace
from falousi.api.views import entry_view
from falousi.core import Core, Settings
from falousi.domain import messages
from falousi.llm.factory import FoundryConfig
from falousi.runtime.model_steps import build_core_steps

NOW = datetime(2026, 12, 21, 10, 0, tzinfo=UTC)


class _MemSink:
    SLOW_SAVE_MS = 10_000.0
    last_save_ms = 0.0

    def __init__(self) -> None:
        self.saved: list[Any] = []

    def save(self, traced: Any) -> float:
        self.saved.append(traced)
        return 0.1


def test_fast_path_memory_rule_on_capture_and_owner_note_protection(store: Any) -> None:
    store.merge(
        "memories",
        "mem_cafe",
        {
            "origin": "owner",
            "enabled": True,
            "priority": 10,
            "label": "Cozy Cafe",
            "raw_payee_pattern": "PAYMOB*COZY",
            "set_note": "قهوة الصبح",
            "set_category_name": "أكل › قهوة",
        },
    )
    bot = Bot(store)
    reply = bot.say("PAYMOB*COZY CAFE 85", add(85, "PAYMOB*COZY CAFE"))
    saved = next(row for row in bot.saved() if row["amount_pt"] == 8500)
    assert saved["note"] == "قهوة الصبح"
    assert saved["raw_note"] == "PAYMOB*COZY CAFE"
    assert saved["category"] == "أكل › قهوة"
    assert saved["category_source"] == "rule"
    assert saved["category_reason"] == "raw_payee"
    assert saved["memory_rule_id"] == "mem_cafe"
    assert saved["memory_source"] == "rule"
    assert saved["memory_reason"] == "raw_payee"
    assert json.loads(saved["memory_fields"]) == ["category", "note"]
    assert saved["memory_confidence"] == 1.0
    assert messages.memory_applied_line("قهوة الصبح", "أكل › قهوة", "raw_payee") in reply

    store.merge(
        "memories",
        "mem_star",
        {
            "origin": "owner",
            "enabled": True,
            "priority": 5,
            "label": "Starbucks",
            "keyword": "مع كريم",
            "set_note": "قهوة",
            "set_category_name": "أكل › قهوة",
        },
    )
    bot.say("قهوة مع كريم 95", add(95, "قهوة مع كريم"))
    owner_row = next(row for row in bot.saved() if row["amount_pt"] == 9500)
    assert owner_row["note"] == "قهوة مع كريم"
    assert owner_row["raw_note"] == ""
    assert owner_row["category"] == "أكل › قهوة"
    assert json.loads(owner_row["memory_fields"]) == ["category"]


def test_fast_path_sms_merchant_and_memory_rule_transparency(store: Any) -> None:
    store.merge(
        "merchants",
        "m_alnour",
        {
            "name": "أسواق النور",
            "aliases": json.dumps(["alnourmarket"], ensure_ascii=False),
            "category": "أكل › بقالة",
            "default_note": "بقالة النور",
            "default_kind": "free",
            "rule_mode": "fixed",
            "count": 3,
        },
    )
    store.merge(
        "memories",
        "mem_pay",
        {
            "origin": "owner",
            "enabled": True,
            "priority": 10,
            "label": "Raw POS",
            "raw_payee_pattern": "GEIDEA*CORNER SHOP",
            "set_note": "سوبرماركت الناصية",
            "set_category_name": "أكل › بقالة",
        },
    )
    bot = Bot(store)
    notices: list[str] = []

    def sms_reader(text: str) -> Any:
        payee = "FAWRY*ALNOUR MARKET" if "ALNOUR" in text else "GEIDEA*CORNER SHOP"
        return SimpleNamespace(
            kind="money",
            amount=120.0,
            direction="spend",
            payee=payee,
            merchant=payee,
            category="",
            account="",
            to_account="",
            day=21,
            month=12,
            year=2026,
            time="09:15",
            reference=f"ref-{payee}",
            balance=None,
            card_last4="",
            currency="EGP",
            kind_hint="purchase",
            refund=False,
        )

    res1 = bot.core.ingest_sms(
        "Purchase 120 EGP at FAWRY*ALNOUR MARKET",
        read_sms=sms_reader,
        notify=lambda txt, **_k: notices.append(txt),
        now=NOW,
    )
    row1 = store.get("transactions", res1["entry_id"])
    assert row1["note"] == "بقالة النور"
    assert row1["raw_note"] == "FAWRY*ALNOUR MARKET"
    assert row1["category"] == "أكل › بقالة"
    assert row1["category_source"] == "rule"
    assert row1["category_reason"] == "merchant"
    assert row1["memory_source"] == "rule"
    assert json.loads(row1["memory_fields"]) == ["category", "note"]
    assert "ذكّرتني" in notices[-1]

    res2 = bot.core.ingest_sms(
        "Purchase 120 EGP at GEIDEA*CORNER SHOP",
        read_sms=sms_reader,
        notify=lambda txt, **_k: notices.append(txt),
        now=NOW,
    )
    row2 = store.get("transactions", res2["entry_id"])
    assert row2["note"] == "سوبرماركت الناصية"
    assert row2["raw_note"] == "GEIDEA*CORNER SHOP"
    assert row2["category"] == "أكل › بقالة"
    assert row2["memory_rule_id"] == "mem_pay"
    assert row2["memory_source"] == "rule"
    assert "ذكّرتني" in notices[-1]


def test_enrich_runs_memory_before_categorize_and_stamps_enrich_trace(
    store: Any, monkeypatch: Any
) -> None:
    order: list[str] = []
    seen_notes: list[str] = []
    store.merge(
        "memories",
        "mem_note_only",
        {
            "origin": "owner",
            "enabled": True,
            "priority": 10,
            "label": "Cafe Alias",
            "raw_payee_pattern": "PAYMOB*RAW CAFE",
            "set_note": "قهوة المكتب",
        },
    )
    row_key = "0000000000001-enrich1"
    store.merge(
        "transactions",
        row_key,
        {
            "id": "enrich1",
            "date": "2026-12-21",
            "time": "09:00",
            "created_utc": NOW.isoformat(),
            "amount_pt": 7500,
            "my_share_pt": 7500,
            "kind": "free",
            "note": "PAYMOB*RAW CAFE",
            "raw_note": "",
            "category": "",
            "category_source": "",
            "deleted": False,
        },
    )
    import falousi.categories as cats_mod
    import falousi.memory as mem_mod

    orig_mem = mem_mod.run_memory_graph

    def spy_mem(core: Any, row: dict[str, Any], *, now: datetime) -> dict[str, Any]:
        order.append("memory")
        return orig_mem(core, row, now=now)

    def spy_cat(_core: Any, row: dict[str, Any], **_kw: Any) -> dict[str, Any]:
        order.append("categorize")
        seen_notes.append(row["note"])
        store.merge(
            "transactions",
            row_key,
            {"category": "أكل › قهوة", "category_id": "cat_coffee", "category_source": "ai"},
        )
        return {"category": "أكل › قهوة", "category_id": "cat_coffee", "category_source": "ai"}

    monkeypatch.setattr(mem_mod, "run_memory_graph", spy_mem)
    monkeypatch.setattr(cats_mod, "run_categorize_graph", spy_cat)
    core = Core(
        store,
        lambda *_a, **_k: None,
        Settings(),
        categorize_decision=lambda _payload: {},
        fit_category=lambda **_k: "أكل",
    )
    sink = _MemSink()
    with trace.request(sink, "job", "enrich"):
        active_id = trace.current_id()
        res = core.enrich_entry(row_key, NOW)

    assert order == ["memory", "categorize"]
    assert seen_notes == ["قهوة المكتب"]
    assert res["updated"] is True
    assert "enrich_trace" in res["fields"]
    saved = store.get("transactions", row_key)
    assert saved["enrich_trace"] == active_id
    assert saved["note"] == "قهوة المكتب"
    assert saved["raw_note"] == "PAYMOB*RAW CAFE"
    assert saved["category"] == "أكل › قهوة"


def test_v2_gate_prefers_langgraph_even_when_fit_category_present(
    store: Any, monkeypatch: Any
) -> None:
    calls: list[str] = []
    import falousi.categories as cats_mod

    monkeypatch.setattr(
        cats_mod,
        "run_categorize_graph",
        lambda *_a, **_k: (
            calls.append("graph") or {"category": "أكل › قهوة", "category_id": "c_coffee"}
        ),
    )
    monkeypatch.setattr(
        cats_mod,
        "categorize_receipt_lines_v2",
        lambda *_a, **_k: calls.append("lines_v2") or "",
    )
    core = Core(
        store,
        lambda *_a, **_k: None,
        Settings(),
        categorize=lambda **_k: calls.append("legacy_cat") or "مواصلات",
        fit_category=lambda **_k: calls.append("legacy_fit") or "مواصلات",
        categorize_decision=lambda _p: {},
        categorize_lines_v2=lambda _p: {},
    )
    row_key = "0000000000002-v2gate"
    row = {
        "RowKey": row_key,
        "id": "v2gate",
        "date": "2026-12-21",
        "created_utc": NOW.isoformat(),
        "amount_pt": 5000,
        "my_share_pt": 5000,
        "kind": "free",
        "note": "لاتيه",
        "category": "",
        "category_source": "",
        "deleted": False,
    }
    store.merge("transactions", row_key, row)
    assert core.suggest_category(row, now=NOW) == "أكل › قهوة"
    core.enrich_entry(row_key, NOW)
    assert "graph" in calls
    assert "lines_v2" in calls
    assert "legacy_cat" not in calls
    assert "legacy_fit" not in calls


def test_views_understood_and_memory_saved_on_patch(store: Any) -> None:
    row = {
        "RowKey": "0000000000003-view",
        "date": "2026-12-21",
        "time": "09:10",
        "created_utc": NOW.isoformat(),
        "amount_pt": 8500,
        "my_share_pt": 8500,
        "kind": "free",
        "note": "قهوة",
        "raw_note": "PAYMOB*CAFE",
        "merchant": "Cozy Cafe",
        "merchant_id": "m_cozy",
        "category": "أكل › قهوة",
        "category_source": "rule",
        "category_rule_id": "mem_1",
        "category_reason": "raw_payee",
        "enrich_trace": "tr_123",
        "memory_rule_id": "mem_1",
        "memory_source": "rule",
        "memory_reason": "raw_payee",
        "memory_fields": json.dumps(["category", "note"], ensure_ascii=False),
        "memory_confidence": 1.0,
        "memory_suggestion": json.dumps({"note": "قهوة"}, ensure_ascii=False),
    }
    view = entry_view(row)
    assert view["merchant_id"] == "m_cozy"
    assert view["raw_note"] == "PAYMOB*CAFE"
    assert view["enrich_trace"] == "tr_123"
    assert view["memory_rule_id"] == "mem_1"
    assert view["memory_source"] == "rule"
    assert view["memory_reason"] == "raw_payee"
    assert view["memory_fields"] == ["category", "note"]
    assert view["memory_confidence"] == 1.0
    assert view["memory_suggestion"] == {"note": "قهوة"}

    store.merge(
        "memories",
        "mem_web",
        {
            "origin": "owner",
            "enabled": True,
            "priority": 10,
            "label": "Cozy",
            "raw_payee_pattern": "PAYMOB*COZY",
            "set_note": "قهوة",
            "set_category_name": "أكل › قهوة",
        },
    )
    web = Client(store)
    created = web.post("entries", {"amount": 85, "note": "PAYMOB*COZY", "kind": "free"})
    understood = created["understood"]
    assert understood["category"] == "أكل › قهوة"
    assert understood["category_source"] == "rule"
    assert understood["category_rule_id"] == "mem_web"
    assert understood["category_reason"] == "raw_payee"
    assert understood["memory_source"] == "rule"
    assert understood["memory_rule_id"] == "mem_web"
    assert understood["memory_reason"] == "raw_payee"
    assert understood["memory_fields"] == ["category", "note"]

    patched = web.post(
        f"entries/{created['entry']['id']}",
        {"merchant": "Cozy Cafe", "category": "أكل › قهوة", "merchant_rule": "always"},
        method="PATCH",
    )
    assert patched["memory_saved"]["merchant"] == "Cozy Cafe"
    assert patched["memory_saved"]["mode"] == "always"
    assert "Cozy Cafe" in patched["memory_saved"]["summary"]


def test_build_core_steps_exposes_suggest_memory(store: Any, monkeypatch: Any) -> None:
    import falousi.memory as mem_mod

    seen: list[dict[str, Any]] = []

    def fake_llm(
        _client: Any, _deployment: str, payload: dict[str, Any], on_usage: Any = None
    ) -> Any:
        seen.append(payload)
        assert callable(on_usage)
        return {"note": "قهوة", "confidence": 0.9}

    monkeypatch.setattr(mem_mod, "llm_suggest_memory", fake_llm)
    cfg = FoundryConfig(
        base_url="https://example.invalid/openai/v1/",
        api_key="test-key",
        parse_deployment="gpt-parse",
        analysis_deployment="gpt-analysis",
    )
    steps = build_core_steps(httpx.Client(), cfg, lambda: object(), store)
    out = steps["suggest_memory"]({"entry": {"note": "PAYMOB*CAFE", "row_key": "r1"}})
    assert out == {"note": "قهوة", "confidence": 0.9}
    assert seen and seen[0]["entry"]["row_key"] == "r1"
