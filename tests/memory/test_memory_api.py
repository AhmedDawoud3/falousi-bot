"""Tests for Memory CRUD API, test/preview, suggest/apply, and chat memory tools."""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import pytest
from helpers import NOW, Bot, add

from falousi import auth, webapi
from falousi.agent import CHAT_TOOLS, READ_TOOLS, WRITE_TOOLS, Agent
from falousi.agent.tools.schemas import ACCESS, ForgetMemory, ListMemories, RememberRule
from falousi.memory.schemas import MemorySuggestionOutput, SuggestedRuleSpec
from falousi.storage.store import transaction_row

SECRET = "test-session-secret"
BASE = "https://app.example"


class _Client:
    def __init__(self, store: Any) -> None:
        self.bot = Bot(store)
        self.api = webapi.WebApi(self.bot.core, SECRET, BASE, lambda _a, _c: "")
        self.cookie = auth.session_cookie(SECRET, NOW).split(";")[0]

    def call(self, method: str, path: str, data: dict[str, Any] | None = None) -> Any:
        headers = {"origin": BASE, "cookie": self.cookie}
        body = json.dumps(data or {}).encode()
        return self.api.handle(method, f"/api/{path}", {}, headers, body, NOW)

    def req(self, method: str, path: str, data: dict[str, Any] | None = None) -> dict[str, Any]:
        res = self.call(method, path, data)
        assert res.status == 200, (method, path, res.status, res.body)
        return json.loads(res.body)


class _ScriptedModel:
    def __init__(self, *turns: Any) -> None:
        self.turns = list(turns)
        self.calls: list[dict[str, Any]] = []
        self.responses = SimpleNamespace(create=self.create)

    def create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        turn = self.turns.pop(0) if self.turns else "تمام"
        usage = SimpleNamespace(input_tokens=100, output_tokens=20)
        if isinstance(turn, str):
            return SimpleNamespace(output=[], output_text=turn, usage=usage)
        output = [
            SimpleNamespace(
                type="function_call",
                call_id=f"c{i}",
                name=name,
                arguments=json.dumps(args, ensure_ascii=False),
            )
            for i, (name, args) in enumerate(turn)
        ]
        return SimpleNamespace(output=output, output_text="", usage=usage)


def _tool_outputs(model: _ScriptedModel) -> list[dict[str, Any]]:
    return [
        json.loads(item["output"])
        for item in model.calls[-1]["input"]
        if isinstance(item, dict) and item.get("type") == "function_call_output"
    ]


def _seed_tx(
    store: Any, short_id: str, offset: int, amount_pt: int, **fields: Any
) -> dict[str, Any]:
    row = transaction_row(
        NOW,
        short_id,
        offset=offset,
        date=fields.pop("date", "2026-10-15"),
        amount_pt=amount_pt,
        my_share_pt=amount_pt,
        kind=fields.pop("kind", "free"),
        category=fields.pop("category", "أكل"),
        note=fields.pop("note", short_id),
        source="manual",
        channel="web",
        account=fields.pop("account", "cash"),
        message_id=short_id,
        **fields,
    )
    store.add_transactions([row])
    return row


def _seed_merchant(store: Any, row_key: str, **fields: Any) -> None:
    base = {
        "name": "",
        "name_en": "",
        "name_ar": "",
        "aliases": "[]",
        "store_type": "",
        "rule_mode": "auto",
        "category": "",
        "default_note": "",
        "default_kind": "",
        "count": 0,
        "last_date": "",
        "merged_into": "",
    }
    store.merge("merchants", row_key, base | fields)


def _seed_cat(store: Any, cid: str, name_en: str, name_ar: str) -> None:
    store.merge(
        "categories",
        cid,
        {
            "id": cid,
            "name_en": name_en,
            "name_ar": name_ar,
            "canonical": name_ar,
            "canonical_en": name_en,
            "parent_id": "",
        },
    )


@pytest.fixture
def web(store: Any) -> _Client:
    return _Client(store)


def test_memory_crud_and_legacy_migration_no_resurrect(web: _Client, store: Any) -> None:
    _seed_merchant(
        store,
        "mer_kfc01",
        name="KFC",
        name_en="KFC",
        name_ar="كنتاكي",
        aliases=json.dumps(["kfc", "كنتاكي"], ensure_ascii=False),
        rule_mode="fixed",
        category="أكل › مطاعم",
        default_note="وجبة",
        default_kind="free",
    )

    first = web.req("GET", "memories")["memories"]
    assert len(first) == 1
    leg = first[0]
    assert leg["id"].startswith("mem_leg_")
    assert leg["origin"] == "migrated"
    assert leg["set_note"] == "وجبة"

    # Disable migrated rule and ensure GET preserves disabled state.
    patched = web.req("PATCH", f"memories/{leg['id']}", {"enabled": False})["memory"]
    assert patched["enabled"] is False
    assert web.req("GET", "memories")["memories"][0]["enabled"] is False

    # Delete migrated rule: tombstone prevents resurrection on GET; undo restores it.
    deleted = web.req("DELETE", f"memories/{leg['id']}")
    assert store.get("memories", leg["id"]) is None
    assert web.req("GET", "memories")["memories"] == []
    web.req("POST", f"runs/{deleted['run_id']}/undo")
    assert [m["id"] for m in web.req("GET", "memories")["memories"]] == [leg["id"]]

    # Owner create -> patch (clear min/max bounds) -> delete -> 404.
    created = web.req(
        "POST",
        "memories",
        {
            "label": "Morning coffee",
            "keyword": "قهوة",
            "min_amount_pt": 4000,
            "max_amount_pt": 6000,
            "time_window": "morning",
            "day_type": "weekday",
            "set_note": "قهوة الصبح",
            "set_kind": "free",
            "priority": 10,
        },
    )["memory"]
    assert created["id"].startswith("mem_")
    assert created["origin"] == "owner"
    assert created["min_amount_pt"] == 4000
    assert created["priority"] == 10

    cleared = web.req(
        "PATCH",
        f"memories/{created['id']}",
        {"min_amount_pt": None, "max_amount_pt": None, "priority": 20},
    )["memory"]
    assert cleared["min_amount_pt"] is None
    assert cleared["max_amount_pt"] is None
    assert cleared["priority"] == 20

    assert web.call("PATCH", "memories/mem_missing", {"label": "x"}).status == 404
    assert web.call("DELETE", "memories/mem_missing").status == 404
    web.req("DELETE", f"memories/{created['id']}")
    assert store.get("memories", created["id"]) is None


@pytest.mark.parametrize(
    "payload",
    [
        {"label": "no cond", "set_note": "x"},
        {"label": "no action", "keyword": "coffee"},
        {"keyword": "x", "set_note": "y", "min_amount_pt": 500, "max_amount_pt": 100},
        {"keyword": "x", "set_note": "y", "time_window": "25:99-01:00"},
        {"keyword": "x", "set_note": "y", "day_type": "holiday"},
        {"keyword": "x", "set_kind": "invalid"},
    ],
)
def test_memory_validation_rejects_bad_rules(web: _Client, payload: dict[str, Any]) -> None:
    assert web.call("POST", "memories", payload).status == 400


def test_memory_test_and_preview_endpoints(web: _Client, store: Any) -> None:
    _seed_merchant(
        store,
        "mer_inst01",
        name="InstaPay Coffee",
        name_en="InstaPay Coffee",
        name_ar="قهوة انستاباي",
        aliases=json.dumps(["instapay coffee", "قهوة انستاباي"], ensure_ascii=False),
    )
    tx1 = _seed_tx(
        store,
        "t1",
        1,
        5500,
        note="InstaPay Coffee",
        merchant="InstaPay Coffee",
        merchant_key="instapaycoffee",
        merchant_id="mer_inst01",
        time="08:30",
        date="2026-10-15",
    )
    _seed_tx(store, "t2", 2, 12000, note="Supermarket", time="19:00", date="2026-10-15")
    _seed_tx(
        store, "t3", 3, 5500, note="InstaPay Coffee", time="08:30", date="2026-10-15", deleted=True
    )

    # Test with condition-only rule body (no actions required for matching test).
    body_test = web.req("POST", "memories/test", {"keyword": "instapay", "time_window": "morning"})
    assert body_test["count"] == 1
    assert body_test["matches"][0]["id"] == tx1["RowKey"]
    assert web.call("POST", "memories/test", {"label": "empty"}).status == 400
    assert web.call("POST", "memories/test", {"rule_id": "mem_nope"}).status == 404

    rule = web.req(
        "POST",
        "memories",
        {
            "label": "Morning brew",
            "merchant_id": "mer_inst01",
            "min_amount_pt": 5500,
            "max_amount_pt": 5500,
            "time_window": "morning",
            "set_note": "قهوة الشغل",
            "set_category_name": "قهوة",
            "set_kind": "free",
        },
    )["memory"]
    id_test = web.req("POST", "memories/test", {"rule_id": rule["id"]})
    assert id_test["count"] == 1

    # Preview returns exact deterministic match with zero LLM calls.
    hit = web.req(
        "POST",
        "memories/preview",
        {"merchant": "قهوة انستاباي", "amount": 55, "time": "08:45", "date": "2026-10-15"},
    )["match"]
    assert hit is not None
    assert hit["rule_id"] == rule["id"]
    assert hit["actions"]["note"] == "قهوة الشغل"
    assert hit["specificity"] > 0

    miss = web.req("POST", "memories/preview", {"merchant": "Unknown", "amount_pt": 9900})["match"]
    assert miss is None


def test_entry_suggest_dry_run_and_apply_suggestion_with_rule_and_undo(
    web: _Client, store: Any
) -> None:
    _seed_merchant(
        store,
        "mer_vod01",
        name="Vodafone",
        name_en="Vodafone",
        name_ar="فودافون",
        aliases=json.dumps(["vodafone", "فودافون"], ensure_ascii=False),
    )
    _seed_cat(store, "cat_bills", "Bills", "فواتير")
    tx = _seed_tx(store, "s1", 1, 20000, note="POS 9912 VODAFONE", kind="free", category="أكل")

    called: list[dict[str, Any]] = []

    def fake_suggest(payload: dict[str, Any]) -> MemorySuggestionOutput:
        called.append(payload)
        return MemorySuggestionOutput(
            note="باقة موبايل",
            merchant_id="mer_vod01",
            merchant_name_en="Vodafone",
            merchant_name_ar="فودافون",
            category_id="cat_bills",
            kind="fixed",
            confidence=0.65,
            reasoning="Matches past Vodafone bill.",
            suggested_rule=SuggestedRuleSpec(
                label="Vodafone bill",
                merchant_id="mer_vod01",
                raw_payee_pattern="VODAFONE",
                amount_exact_pt=20000,
                set_note="باقة موبايل",
                set_category_id="cat_bills",
                set_kind="fixed",
            ),
        )

    web.bot.core._suggest_memory = fake_suggest
    before = store.get("transactions", tx["RowKey"])
    suggested = web.req("POST", f"entries/{tx['RowKey']}/suggest")
    assert suggested["ok"] is True
    assert len(called) == 1
    assert store.get("transactions", tx["RowKey"]) == before
    assert web.call("POST", "entries/missing/suggest").status == 404

    # Persist suggestion chip and apply it with remember_as_rule=True.
    store.merge(
        "transactions",
        tx["RowKey"],
        {"memory_suggestion": json.dumps(suggested["result"]["suggestion"], ensure_ascii=False)},
    )
    applied = web.req(
        "POST",
        f"entries/{tx['RowKey']}/apply-suggestion",
        {"remember_as_rule": True},
    )
    assert applied["ok"] is True
    after = store.get("transactions", tx["RowKey"])
    assert after["note"] == "باقة موبايل"
    assert after["raw_note"] == "POS 9912 VODAFONE"
    assert after["merchant_id"] == "mer_vod01"
    assert after["merchant"] == "Vodafone"
    assert after["category_id"] == "cat_bills"
    assert after["category"] == "فواتير"
    assert after["kind"] == "fixed"
    assert after["memory_suggestion"] == ""
    created_rule = applied["memory_rule"]
    assert created_rule is not None
    assert created_rule["set_note"] == "باقة موبايل"
    assert store.get("memories", created_rule["id"]) is not None

    # Undo reverts both the entry edit and the newly remembered rule.
    web.req("POST", f"runs/{applied['run_id']}/undo")
    reverted = store.get("transactions", tx["RowKey"])
    assert reverted["note"] == "POS 9912 VODAFONE"
    assert store.get("memories", created_rule["id"]) is None

    # Direct body suggestion also works without stored memory_suggestion.
    direct = web.req(
        "POST",
        f"entries/{tx['RowKey']}/apply-suggestion",
        {"suggestion": {"note": "فاتورة خط", "kind": "fixed"}},
    )
    assert direct["entry"]["note"] == "فاتورة خط"
    assert store.get("transactions", tx["RowKey"])["raw_note"] == "POS 9912 VODAFONE"


def test_agent_memory_tools_and_audit_undo(store: Any) -> None:
    assert ListMemories in ACCESS["read"]
    assert ListMemories in READ_TOOLS
    assert ListMemories in CHAT_TOOLS
    assert RememberRule in ACCESS["notes"]
    assert ForgetMemory in ACCESS["notes"]
    assert RememberRule in WRITE_TOOLS
    assert ForgetMemory in WRITE_TOOLS
    assert RememberRule in CHAT_TOOLS
    assert ForgetMemory in CHAT_TOOLS

    bot = Bot(store)
    _seed_merchant(
        store,
        "mer_caf01",
        name="Costa",
        name_en="Costa",
        name_ar="كوستا",
        aliases=json.dumps(["costa", "كوستا"], ensure_ascii=False),
    )
    _seed_cat(store, "cat_coffee", "Coffee", "قهوة")
    bot.say("قهوة", add(50, category="قهوة"))

    remember_call = (
        "RememberRule",
        {
            "label": "Costa morning",
            "merchant": "كوستا",
            "amount_egp": 75.5,
            "time_window": "morning",
            "day_type": "weekday",
            "set_note": "لاتيه الصبح",
            "set_merchant": "costa",
            "set_category": "قهوة",
            "set_kind": "free",
        },
    )
    model = _ScriptedModel([remember_call], "حفظت القاعدة")
    agent = Agent(bot.core, model, "parse", [].append)
    turn = agent.chat_turn("افتكر كوستا الصبح", NOW, source="chat")
    assert turn["changes"] == 1
    out = _tool_outputs(model)[0]
    assert out["ok"] is True
    saved = store.get("memories", out["id"])
    assert saved is not None
    assert saved["merchant_id"] == "mer_caf01"
    assert saved["min_amount_pt"] == 7550
    assert saved["max_amount_pt"] == 7550
    assert saved["set_category_id"] == "cat_coffee"
    assert saved["set_merchant_id"] == "mer_caf01"

    # ListMemories returns rules sorted by (-priority, -hits, label).
    store.merge(
        "memories", "mem_hi0001", {"label": "Zeta", "priority": 50, "hits": 1, "set_note": "z"}
    )
    list_model = _ScriptedModel([("ListMemories", {})], "تمام")
    list_agent = Agent(bot.core, list_model, "parse", [].append)
    list_agent.chat_turn("اعرض القواعد", NOW, source="chat")
    listed = _tool_outputs(list_model)[0]["memories"]
    assert [m["id"] for m in listed] == ["mem_hi0001", out["id"]]

    # ForgetMemory deletes with Audit and undo restores it.
    forget_model = _ScriptedModel([("ForgetMemory", {"id": out["id"]})], "مسحتها")
    forget_agent = Agent(bot.core, forget_model, "parse", [].append)
    forget_turn = forget_agent.chat_turn("انسى قاعدة كوستا", NOW, source="chat")
    assert forget_turn["changes"] == 1
    assert store.get("memories", out["id"]) is None
    forget_agent.undo_run(forget_turn["run_id"])
    assert store.get("memories", out["id"]) is not None

    # Undo of RememberRule removes the created rule.
    agent.undo_run(turn["run_id"])
    assert store.get("memories", out["id"]) is None
    assert len(store.rows("memories")) == 1

    # Validation errors returned as tool error dicts.
    bad_model = _ScriptedModel(
        [("RememberRule", {"keyword": "x", "set_note": "y", "time_window": "bad"})],
        "تمام",
    )
    Agent(bot.core, bad_model, "parse", [].append).chat_turn("اختبار", NOW, source="chat")
    assert "error" in _tool_outputs(bad_model)[0]
