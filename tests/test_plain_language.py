"""Slice 20: Plain-language EN/AR parity and API formula inputs."""

import json
import subprocess
from pathlib import Path

from test_web import Client

from falousi import planner
from falousi.storage.store import TRANSACTION_DEFAULTS

I18N_DIR = Path(__file__).resolve().parent.parent / "web" / "src" / "i18n"


def _load_i18n_schema() -> dict:
    """Import static en/ar dictionaries via Node ESM so parity checks need no node_modules."""
    en_uri = (I18N_DIR / "en.js").as_uri()
    ar_uri = (I18N_DIR / "ar.js").as_uri()
    script = (
        f'import {{ en }} from "{en_uri}";\n'
        f'import {{ ar }} from "{ar_uri}";\n'
        "const TEXT = { en, ar };\n"
        + """
function describe(node, prefix = "") {
  const out = {};
  for (const [k, v] of Object.entries(node)) {
    const path = prefix ? `${prefix}.${k}` : k;
    if (v && typeof v === "object" && !Array.isArray(v)) {
      Object.assign(out, describe(v, path));
    } else if (typeof v === "function") {
      let sample = "";
      try {
        sample = String(v({
          opening: "100 EGP", splitIn: "200 EGP", spent: "50 EGP", remaining: "250 EGP",
          budget: "300 EGP", days: 10, n: 2, amount: "100 EGP", date: "2026-10-01",
          count: 3, used: "50 EGP", total: "300 EGP", pace: "10 EGP", day: "Mon", amt: "50 EGP",
          pct: 25, breakdown: "Cash 100", dailyPace: "10 EGP",
          cash: "100", people: "50", investments: "200", salariesLeft: 2, monthlySaving: "50",
          salariesTotal: "100", available: "450", upfront: "10", monthlyCost: "40", months: 3,
          needed: "130", afterPath: "320", afterGoals: "300", runway: "8",
          fullInv: "200", reducedInv: "160", availableDown: "410", afterPathDown: "280",
          value: "500", cost: "400", unrealized: "100", realized: "25", holdingsCount: 2, tradesCount: 4,
          owedToMe: "150", iOwe: "30", net: "120", name: "Ali", positive: "150", negative: "30",
          statusText: "on pace", month: "2026-10", income: "1000", free: "300", fixed: "200", goal: "100",
          mine: "400", gross: "500",
        }));
      } catch (err) {
        sample = String(err);
      }
      out[path] = { type: "function", sample };
    } else {
      out[path] = { type: typeof v, value: v };
    }
  }
  return out;
}
console.log(JSON.stringify({ en: describe(TEXT.en), ar: describe(TEXT.ar) }));
"""
    )
    proc = subprocess.run(
        ["node", "--input-type=module", "-"],
        input=script,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    return json.loads(proc.stdout)


def test_i18n_en_ar_key_parity_and_plain_language():
    data = _load_i18n_schema()
    en = data["en"]
    ar = data["ar"]

    missing_in_ar = sorted(set(en) - set(ar))
    missing_in_en = sorted(set(ar) - set(en))
    assert not missing_in_ar, f"Missing in AR: {missing_in_ar}"
    assert not missing_in_en, f"Missing in EN: {missing_in_en}"

    type_mismatches = [k for k in en if en[k]["type"] != ar[k]["type"]]
    assert not type_mismatches, f"Type mismatches EN vs AR: {type_mismatches}"

    all_en_strings = " ".join(v["value"] for v in en.values() if v["type"] == "string")
    jargon_en = [
        "Runway",
        "Income & runway paths",
        "Investments -20%",
        "Base case",
        "Paydays left",
        "Monthly burn",
        "Upfront cost",
        "After path",
        "Cost basis",
        "Unrealized P&L",
        "Realized P&L",
        "Holdings & cost basis",
        "Forgive (count as spend)",
        "Write off (no spend impact)",
        "Receivables / People",
        "Monthly cash-flow mix",
        "Liquid accounts",
        "Agent insight",
    ]
    for bad in jargon_en:
        assert bad not in all_en_strings, f"Jargon still present in EN copy: {bad}"

    assert en["chartsUi.basis.mine"]["value"] == "My share"
    assert en["chartsUi.basis.gross"]["value"] == "Full amount"

    for key in (
        "accounts",
        "insight",
        "costBasis",
        "unrealizedGain",
        "realizedGain",
        "forgive",
        "keepIt",
        "withPeople",
        "monthHistory",
    ):
        assert ar[key]["value"].strip()
    assert ar["accounts"]["value"] != "الحسابات السائلة"
    assert ar["insight"]["value"] != "ملاحظة الوكيل الذكي"
    assert ar["costBasis"]["value"] != "التكلفة"
    assert ar["unrealizedGain"]["value"] != "غير محقق"
    assert ar["realizedGain"]["value"] != "محقق"

    expected_formula_fns = [
        "homeAccountsFormulaExplain",
        "homeInsightFormulaExplain",
        "incomeUi.lastsFormulaExplain",
        "plannerUi.availableFormulaExplain",
        "plannerUi.afterPathFormulaExplain",
        "plannerUi.downFormulaExplain",
        "investFormulaExplain",
        "peopleFormulaExplain",
        "personFormulaExplain",
        "chartsUi.paceFormulaExplain",
        "chartsUi.cashflowFormulaExplain",
        "chartsUi.basisFormulaExplain",
    ]
    for path in expected_formula_fns:
        assert path in en and en[path]["type"] == "function", f"Missing EN formula helper {path}"
        assert path in ar and ar[path]["type"] == "function", f"Missing AR formula helper {path}"
        assert en[path]["sample"].strip()
        assert ar[path]["sample"].strip()


def test_api_formula_inputs_for_help_popovers(store):
    from datetime import datetime
    from zoneinfo import ZoneInfo

    store.merge("state", "config", {"monthly_budget_pt": 500_000, "budget_mode": "monthly"})
    store.merge("plans", "2026-10", {"income_pt": 700_000, "free_pt": 500_000, "fixed_pt": 190_000})
    store.merge(
        "accounts",
        "cash",
        {"name": "Cash", "type": "cash", "opening_balance_pt": 100_000, "is_default": True},
    )
    store.merge(
        "accounts", "thndr", {"name": "Thndr", "type": "investment", "opening_balance_pt": 0}
    )
    store.merge(
        "goals", "g1", {"name": "Laptop", "price_pt": 200_000, "priority": 1, "status": "active"}
    )
    store.merge("people", "ali", {"name": "Ali"})
    store.merge(
        "paths",
        "p1",
        {
            "name": "Sabbatical",
            "income_end_date": "",
            "monthly_cost_pt": 30_000,
            "upfront_cost_pt": 10_000,
            "months": 4,
            "notes": "",
        },
    )
    store.merge(
        "trades",
        "t1",
        {
            "account": "thndr",
            "ticker": "COMI",
            "asset_class": "stock",
            "side": "buy",
            "quantity": 10.0,
            "price_pt": 5_000,
            "fees_pt": 0,
            "trade_date": "2026-10-01",
            "deleted": False,
        },
    )
    store.merge(
        "valuations",
        "v1",
        {
            "account": "thndr",
            "ticker": "COMI",
            "asset_class": "stock",
            "value_pt": 60_000,
            "as_of": "2026-10-10",
        },
    )
    # Shared expense: I paid 100 EGP, my share 60 EGP, Ali owes me 40 EGP.
    store.merge(
        "transactions",
        "20261005-001",
        TRANSACTION_DEFAULTS
        | {
            "id": "tx1",
            "created_utc": "2026-10-05T12:00:00+02:00",
            "date": "2026-10-05",
            "time": "12:00",
            "amount_pt": 10_000,
            "my_share_pt": 6_000,
            "shares": json.dumps([{"person": "ali", "pt": 4_000}]),
            "kind": "free",
            "account": "cash",
            "note": "Dinner",
        },
    )

    now = datetime(2026, 10, 11, 12, 0, tzinfo=ZoneInfo("Africa/Cairo"))
    fig = planner.path_figures(
        store.get("paths", "p1"),
        {"cash_pt": 90_000, "people_pt": 4_000, "investments_pt": 60_000},
        monthly_saving_pt=10_000,
        goals_left_pt=200_000,
        today=now.date(),
    )
    assert fig["salaries_total_pt"] == 40_000
    assert fig["investments_down_pt"] == 48_000
    assert fig["months_cost_pt"] == 120_000
    assert fig["normal"]["spendable_pt"] == fig["normal"]["available_pt"] - 10_000
    assert (
        fig["investments_down"]["spendable_pt"] == fig["investments_down"]["available_pt"] - 10_000
    )

    client = Client(store)
    plan_res = client.get("planner", at=now)
    assert plan_res["goals_left_pt"] == 200_000
    assert plan_res["paths"][0]["salaries_total_pt"] == 40_000

    inv_res = client.get("investments", at=now)
    assert inv_res["formula"]["total_cost_pt"] == 50_000
    assert inv_res["formula"]["total_value_pt"] == 60_000
    assert inv_res["formula"]["total_unrealized_pt"] == 10_000
    assert inv_res["formula"]["total_realized_pt"] == 0
    assert inv_res["formula"]["holdings_count"] == 1
    assert inv_res["formula"]["trades_count"] == 1

    ppl_res = client.get("people", at=now)
    assert ppl_res["summary"] == {"owed_to_me_pt": 4_000, "i_owe_pt": 0, "net_pt": 4_000}
    ali_formula = ppl_res["formula"]["ali"]
    assert ali_formula["positive_pt"] == 4_000
    assert ali_formula["negative_pt"] == 0
    assert ali_formula["balance_pt"] == 4_000

    dash_res = client.get("dashboard", query={"month": "2026-10"}, at=now)
    assert dash_res["basis_formula"] == {"mine_spend_pt": 6_000, "gross_spend_pt": 10_000}
    assert dash_res["cashflow_formula"]["free_pt"] == 6_000
    assert dash_res["cashflow_formula"]["spent_pt"] == 6_000
