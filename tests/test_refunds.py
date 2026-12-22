"""Slice 22: Refunds lower spending and raise account balance without counting as income."""

import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

import openai.lib._parsing._completions as parsing
import pytest
from helpers import NOW, Bot, add, item, result
from test_session import world  # noqa: F401
from test_sms import SmsWorld
from test_web import Client

from falousi import parser, readers
from falousi.domain import policy
from falousi.domain.dates import TZ
from falousi.storage.store import TRANSACTION_DEFAULTS

ROOT = Path(__file__).resolve().parent.parent


def _parsed(*items, intent="add", confidence="high"):
    return result(intent=intent, items=list(items), confidence=confidence)


def test_refund_lowers_used_and_raises_remaining_in_monthly_and_income_modes(store):
    bot = Bot(store)
    bot.command("/budget 8000", NOW)
    bot.say("جزمة", add(500, "جزمة", category="شوبينج › لبس"))
    assert bot.core.free(NOW).used_pt == 50_000
    assert bot.core.free(NOW).remaining_pt == 750_000

    bot.say(
        "استرديت ٢٠٠",
        _parsed(item(200, "استرداد جزمة", kind="refund", category="")),
    )
    month = bot.core.free(NOW)
    assert month.used_pt == 30_000
    assert month.remaining_pt == 770_000

    client = Client(store)
    home = client.get("home", at=NOW)
    assert home["used_pt"] == 30_000
    assert home["remaining_pt"] == 770_000
    assert home["on_track"]["days"][-1]["used_pt"] == 30_000

    entries = client.get("entries", query={"month": NOW.astimezone(TZ).strftime("%Y-%m")}, at=NOW)
    assert len(entries["days"]) == 1
    assert entries["days"][0]["free_pt"] == 30_000

    # Income mode: refund reduces pool used and raises pool remaining without changing split_in
    bot.core.set_mode("income", NOW)
    client.post("entries", {"kind": "income", "amount": 10000, "note": "مرتب"}, at=NOW)
    income_row = next(r for r in bot.saved() if r["kind"] == "income")
    bot.core.save_allocation(
        income_row["RowKey"],
        {"free": 500_000, "fixed": 500_000, "invest": 0, "safety": 0},
        "manual",
        NOW,
    )

    pool = bot.core.free(NOW)
    assert pool.split_in_pt == 500_000
    assert pool.used_pt == 30_000
    assert pool.remaining_pt == 470_000

    home_inc = client.get("home", at=NOW)
    dash_inc = client.get("dashboard", query={"range": "month"}, at=NOW)
    assert home_inc["used_pt"] == 30_000
    assert home_inc["remaining_pt"] == 470_000
    assert home_inc["on_track"]["days"][-1]["used_pt"] == 30_000
    assert dash_inc["on_track"]["days"][-1]["used_pt"] == 30_000
    assert dash_inc["used_pt"] == 30_000
    assert dash_inc["remaining_pt"] == 470_000


def test_refund_never_appears_in_unsplit_income_and_raises_account_balance(store):
    bot = Bot(store)
    bot.core.set_mode("income", NOW)
    store.merge("accounts", "cash", {"opening_balance_pt": 100_000})

    bot.say("جزمة", add(500, "جزمة", category="لبس"))
    bot.say("refund 200", _parsed(item(200, "refund", kind="refund")))

    assert bot.core.unsplit_income(NOW) == []
    [refund_row] = [r for r in bot.saved() if r["kind"] == "refund"]

    with pytest.raises(ValueError, match="income"):
        bot.core.save_allocation(refund_row["RowKey"], {"free": 20_000}, "manual", NOW)

    balances = policy.account_balances(bot.core.read_accounts(), bot.saved())
    assert balances["cash"] == 70_000

    client = Client(store)
    home = client.get("home", at=NOW)
    assert home["unsplit_count"] == 0
    assert home["unsplit_pt"] == 0
    cash_acc = next(a for a in home["accounts"] if a["id"] == "cash")
    assert cash_acc["balance_pt"] == 70_000


def test_refund_subtracts_charts_categories_items_and_merchants(store):
    bot = Bot(store)
    bot.command("/budget 8000", NOW)
    store.merge("accounts", "cash", {"opening_balance_pt": 200_000})

    day1 = NOW - timedelta(days=2)
    day2 = NOW - timedelta(days=1)
    bot.say(
        "جزمة",
        _parsed(item(500, "جزمة", category="شوبينج › لبس") | {"merchant": "Amazon"}),
        at=day1,
    )
    bot.say("قهوة", add(100, "قهوة", category="أكل › قهوة"), at=day1)
    bot.say("refund", _parsed(item(200, "جزمة", kind="refund") | {"merchant": "Amazon"}), at=day2)

    client = Client(store)
    dash = client.get("dashboard", query={"range": "month", "kinds": "free"}, at=NOW)
    assert dash["summary"]["free_pt"] == 40_000
    assert dash["summary"]["spend_pt"] == 40_000
    assert dash["summary"]["income_pt"] == 0
    assert dash["cashflow_formula"]["free_pt"] == 40_000

    cats = {c["category"]: c for c in dash["categories"]}
    assert cats["شوبينج"]["total_pt"] == 30_000
    assert cats["شوبينج"]["children"][0]["total_pt"] == 30_000
    assert cats["أكل"]["total_pt"] == 10_000

    items = {it["name"]: it for it in dash["top_items"]}
    assert items["جزمة"]["total_pt"] == 30_000

    merchants = {m["name"]: m for m in dash["top_merchants"]}
    assert merchants["Amazon"]["total_pt"] == 30_000

    cash = next(a for a in dash["by_account"] if a["id"] == "cash")
    assert cash["spend_pt"] == 40_000
    assert cash["income_pt"] == 0
    assert cash["balance_pt"] == 160_000

    pts = {p["date"]: p for p in dash["series"]["points"]}
    assert pts[day1.astimezone(TZ).date().isoformat()]["cumulative_pt"] == 60_000
    assert pts[day2.astimezone(TZ).date().isoformat()]["spent_pt"] == -20_000
    assert pts[day2.astimezone(TZ).date().isoformat()]["cumulative_pt"] == 40_000

    wd_total = sum(d["total_pt"] for d in dash["by_weekday"])
    assert wd_total == 40_000


def test_refund_sms_uses_validated_bool_schema_and_saves_kind_refund(world, store):  # noqa: F811
    schema = parsing.type_to_response_format_param(readers.SmsResult)
    assert schema["json_schema"]["strict"] is True
    assert "refund" in schema["json_schema"]["schema"]["properties"]
    assert "refund" in readers.SMS_PROMPT.lower()

    store.merge(
        "accounts",
        "bank",
        {
            "name": "بنك",
            "type": "bank",
            "is_default": False,
            "opening_balance_pt": 100_000,
            "archived": False,
        },
    )
    sms_text = "Your CIB card ending 1234 received a refund of EGP 200.00 from AMAZON. Available balance EGP 1,200.00"
    sms_world = SmsWorld(world)
    import test_sms

    test_sms.READER[sms_text] = {
        "kind": "money",
        "direction": "income",
        "refund": True,
        "amount": 200.0,
        "merchant": "AMAZON",
        "account": "بنك",
        "to_account": None,
        "category": None,
        "day": None,
        "month": None,
        "year": None,
        "balance": 1200.0,
        "confidence": "high",
    }
    try:
        reply = world.deliver({"text": sms_text})
        assert sms_world.reader_calls == 1
        assert "200" in reply
        [row] = store.rows("transactions", "deleted eq false")
        assert row["kind"] == "refund"
        assert row["amount_pt"] == 20_000
        assert row["account"] == "bank"
        sms_now = datetime.fromisoformat(f"{row['date']}T12:00:00+00:00").astimezone(UTC)
        bot = Bot(store)
        assert bot.core.free(sms_now).used_pt == -20_000
        assert policy.account_balances(bot.core.read_accounts(), [row])["bank"] == 120_000
    finally:
        test_sms.READER.pop(sms_text, None)


def test_refund_matches_60_day_free_entry_and_enriches_unmatched(store):
    bot = Bot(store)
    bot.core._categorize = lambda **_: "شوبينج › أونلاين"
    bot.core.record_merchant(
        {"merchant": "Amazon", "store_type": "أونلاين"}, "2026-10-01", category="شوبينج › أونلاين"
    )

    p_merchant = NOW - timedelta(days=15)
    bot.say(
        "amazon purchase",
        _parsed(item(500, "سماعة", category="إلكترونيات") | {"merchant": "Amazon"}),
        at=p_merchant,
    )
    orig_amazon = next(r for r in bot.saved() if r["note"] == "سماعة")
    store.merge(
        "transactions",
        orig_amazon["RowKey"],
        {"category": "إلكترونيات", "category_source": "owner"},
    )

    p_old = NOW - timedelta(days=70)
    bot.say("old jacket", add(900, "جاكيت قديم", category="لبس › قديم"), at=p_old)

    p_note = NOW - timedelta(days=10)
    bot.say("جزمة", add(300, "جزمة", category="لبس › أحذية"), at=p_note)
    orig_shoes = next(r for r in bot.saved() if r["note"] == "جزمة")

    bot.say(
        "refund 200 from Amazon",
        _parsed(
            item(200, "استرداد من Amazon", kind="refund", category="دخل غلط")
            | {"merchant": "Amazon"}
        ),
        at=NOW,
    )
    r_amazon = next(
        r for r in bot.saved() if r["kind"] == "refund" and r.get("merchant") == "Amazon"
    )
    assert r_amazon["category"] == "إلكترونيات"
    assert r_amazon["refund_of"] == orig_amazon["RowKey"]

    bot.say(
        "رجّعت الجزمة وأخدت ٢٠٠",
        _parsed(item(200, "رجّعت الجزمة", kind="refund", category="")),
        at=NOW,
    )
    r_shoes = next(r for r in bot.saved() if r["kind"] == "refund" and r["note"] == "رجّعت الجزمة")
    assert r_shoes["category"] == "لبس › أحذية"
    assert r_shoes["refund_of"] == orig_shoes["RowKey"]

    bot.say(
        "استرديت ٢٠٠ على جاكيت قديم",
        _parsed(item(200, "جاكيت قديم", kind="refund", category="فئة غلط")),
        at=NOW,
    )
    r_old = next(r for r in bot.saved() if r["kind"] == "refund" and r["note"] == "جاكيت قديم")
    assert r_old["refund_of"] == ""
    assert r_old["category"] == ""

    bot.say(
        "استرديت ١٠٠ كيبورد",
        _parsed(item(100, "كيبورد", kind="refund", category="")),
        at=NOW,
    )
    r_unseen = next(r for r in bot.saved() if r["kind"] == "refund" and r["note"] == "كيبورد")
    assert r_unseen["refund_of"] == ""
    assert r_unseen["category"] == ""
    out = bot.core.enrich_entry(r_unseen["RowKey"], NOW)
    assert out["updated"] is True
    assert bot.core.store.get("transactions", r_unseen["RowKey"])["category"] == "شوبينج › أونلاين"


def test_refund_form_edit_preserves_category_and_docs_match(store):
    client = Client(store)
    created_resp = client.call(
        "POST",
        "/api/entries",
        {"kind": "refund", "amount": 150, "note": "مرتجع", "category": "لبس"},
        at=NOW,
    )
    assert created_resp.status == 200, created_resp.body
    created = json.loads(created_resp.body)
    assert created["entry"]["kind"] == "refund"
    assert created["entry"]["category"] == "لبس"

    edited = client.post(
        f"entries/{created['entry']['id']}", {"amount": 175}, method="PATCH", at=NOW
    )
    assert edited["ok"] is True
    entries = client.get("entries", query={"month": NOW.astimezone(TZ).strftime("%Y-%m")}, at=NOW)[
        "entries"
    ]
    updated = next(e for e in entries if e["id"] == created["entry"]["id"])
    assert updated["kind"] == "refund"
    assert updated["amount_pt"] == 17_500
    assert updated["category"] == "لبس"

    assert "refund_of" in TRANSACTION_DEFAULTS
    assert (
        parsing.type_to_response_format_param(parser.ParseResult)["json_schema"]["strict"] is True
    )
    assert "refund" in (ROOT / "falousi" / "capture" / "prompts" / "parse_text.yml").read_text(
        encoding="utf-8"
    )
    spec = (ROOT / "SPEC.md").read_text(encoding="utf-8")
    assert "refund_of" in spec and "`refund`" in spec

    phrases = [
        json.loads(line)
        for line in (ROOT / "tests" / "fixtures" / "phrases.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
        if line.strip()
    ]
    texts = {row["text"]: row for row in phrases}
    for phrase in ("رجّعت الجزمة وأخدت ٢٠٠", "refund 200 from Amazon", "استرديت ٢٠٠"):
        assert phrase in texts, f"Missing refund eval case: {phrase}"
        assert texts[phrase]["kind"] == "refund"

    entry_sheet = (ROOT / "web" / "src" / "entries" / "EntrySheet.ts").read_text(encoding="utf-8")
    assert re.search(r'KINDS(?:\s*:[^=]+)?\s*=\s*\[[^\]]*"refund"', entry_sheet)
    i18n = (ROOT / "web" / "src" / "i18n" / "en.ts").read_text(encoding="utf-8")
    assert 'refund: "Refund"' in i18n
    money_js = (ROOT / "web" / "src" / "ui" / "money.ts").read_text(encoding="utf-8")
    assert '"refund"' in money_js
