"""Slice 4: AI Income Budget Calculator (monthly & income modes, pure math normalization & cap check)."""

import json

from helpers import NOW, Bot
from test_web import BASE, SECRET, STORED_HASH

from falousi import auth, planner, usage, webapi


class _BudgetClient:
    def __init__(self, store, *, suggest_budget=None):
        self.bot = Bot(store)
        self.api = webapi.WebApi(
            self.bot.core,
            SECRET,
            BASE,
            lambda audio, content_type: "",
            password_hash=STORED_HASH,
            suggest_budget=suggest_budget,
        )
        self.cookie = auth.session_cookie(SECRET, NOW).split(";")[0]

    def call(self, method, path, data=None):
        sent = {"origin": BASE, "cookie": self.cookie}
        body = json.dumps(data or {}).encode()
        return self.api.handle(method, path, {}, sent, body, NOW)


def test_budget_calculator_context_and_normalize_enforces_piaster_caps(store):
    store.merge("state", "config", {"budget_mode": "monthly", "profile": "Salaried, payday 25th"})
    store.merge(
        "accounts",
        "cash",
        {
            "name": "كاش",
            "type": "cash",
            "opening_balance_pt": 500_00,
            "default": True,
            "archived": False,
        },
    )
    store.merge(
        "goals",
        "g_active",
        {"name": "Laptop", "price_pt": 1000_00, "priority": 1, "status": "active"},
    )
    store.merge(
        "goals",
        "g_bought",
        {"name": "Phone", "price_pt": 500_00, "priority": 2, "status": "bought"},
    )
    store.merge("plans", "2026-10", {"goal_allocations": json.dumps({"g_active": 400_00})})
    store.add_transactions(
        [
            {
                "PartitionKey": "t",
                "RowKey": "r1",
                "date": "2026-10-05",
                "logged": "2026-10-05 12:00",
                "kind": "fixed",
                "amount_pt": 300_00,
                "my_share_pt": 300_00,
                "account": "cash",
                "deleted": False,
            },
            {
                "PartitionKey": "t",
                "RowKey": "r2",
                "date": "2026-10-10",
                "logged": "2026-10-10 12:00",
                "kind": "free",
                "amount_pt": 200_00,
                "my_share_pt": 200_00,
                "account": "cash",
                "deleted": False,
            },
        ]
    )

    ctx = planner.budget_calculator_context(store, 2000_00, "monthly", NOW, note="Focus on saving")
    assert ctx["income_pt"] == 2000_00
    assert ctx["mode"] == "monthly"
    assert ctx["profile"] == "Salaried, payday 25th"
    assert ctx["note"] == "Focus on saving"
    assert [g["id"] for g in ctx["goals"]] == ["g_active"]
    assert ctx["goals"][0]["left_pt"] == 600_00
    assert ctx["avg_fixed_pt"] == 300_00
    assert ctx["avg_free_pt"] == 200_00

    # Raw suggestion overflows income, includes negative number, bought goal, and over-capped goal.
    raw = {
        "free_egp": 1200,
        "fixed_egp": -50,
        "invest_egp": 900,
        "safety_egp": 400,
        "goals": [
            {"id": "g_active", "amount_egp": 900},
            {"id": "g_bought", "amount_egp": 200},
            {"id": "unknown", "amount_egp": 100},
        ],
        "explanation": "Balanced plan.",
    }
    norm = planner.normalize_budget_suggestion(raw, 2000_00, ctx["goals"])
    assert norm["fixed_pt"] == 0
    assert "g_bought" not in norm["goal_allocations"]
    assert "unknown" not in norm["goal_allocations"]
    assert norm["goal_allocations"].get("g_active", 0) <= 600_00
    total = (
        norm["free_pt"]
        + norm["fixed_pt"]
        + norm["invest_pt"]
        + norm["safety_pt"]
        + sum(norm["goal_allocations"].values())
    )
    assert total <= 2000_00
    assert norm["unallocated_pt"] == 2000_00 - total
    assert all(
        isinstance(v, int) and v >= 0
        for v in [
            norm["free_pt"],
            norm["fixed_pt"],
            norm["invest_pt"],
            norm["safety_pt"],
            *norm["goal_allocations"].values(),
        ]
    )


def test_planner_suggest_endpoint_both_modes_and_ai_cap(store, monkeypatch):
    store.merge("state", "config", {"budget_mode": "income", "profile": "Freelancer"})
    store.merge(
        "goals", "g1", {"name": "Trip", "price_pt": 5000_00, "priority": 1, "status": "active"}
    )

    seen = []

    def fake_suggest(ctx, *, lang="en"):
        seen.append((ctx, lang))
        return {
            "free_egp": 4000,
            "fixed_egp": 3000,
            "invest_egp": 1500,
            "safety_egp": 500,
            "goals": [{"id": "g1", "amount_egp": 1000}],
            "explanation": "Reserve 3k for fixed bills and 1k toward Trip.",
        }

    client = _BudgetClient(store, suggest_budget=fake_suggest)

    bad = client.call("POST", "/api/planner/suggest", {"income": 0, "mode": "monthly"})
    assert bad.status == 400

    res = client.call(
        "POST",
        "/api/planner/suggest",
        {"income": 10000, "mode": "income", "note": "Keep 3k fixed", "lang": "en"},
    )
    assert res.status == 200
    body = json.loads(res.body)
    assert body["ok"] is True
    assert body["income_pt"] == 10000_00
    assert body["free_pt"] == 4000_00
    assert body["fixed_pt"] == 3000_00
    assert body["invest_pt"] == 1500_00
    assert body["safety_pt"] == 500_00
    assert body["goal_allocations"] == {"g1": 1000_00}
    assert body["unallocated_pt"] == 0
    assert "Trip" in body["explanation"]
    assert seen[0][0]["mode"] == "income"
    assert seen[0][1] == "en"

    # When AI monthly cap is exceeded, return 429 ai_cap without calling suggest_budget.
    monkeypatch.setenv("AI_MONTHLY_CAP_USD", "1.0")
    store.merge("state", usage._row(NOW), {"usd": 1.5})
    capped = client.call("POST", "/api/planner/suggest", {"income": 10000, "mode": "monthly"})
    assert capped.status == 429
    assert json.loads(capped.body)["error"] == "ai_cap"
    assert len(seen) == 1
