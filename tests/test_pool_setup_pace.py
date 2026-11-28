"""Slice 12: Empty-pool setup, starting balance, formula inputs, and pool-period pace."""

import json
from datetime import UTC, date, datetime

from test_income import got_paid, income_mode
from test_web import Client

from falousi import planner


def test_pool_formula_inputs_add_up_pure():
    out = planner.pool_formula_inputs(
        mode="income",
        pool_opening_pt=200_000,
        split_in_pt=350_000,
        spent_pt=125_000,
        budget_pt=550_000,
        remaining_pt=425_000,
        days_in_period=30,
    )
    assert out["pool_opening_pt"] == 200_000
    assert out["split_in_pt"] == 350_000
    assert out["spent_pt"] == 125_000
    assert out["remaining_pt"] == 425_000
    assert out["budget_pt"] == 550_000
    assert out["days_in_period"] == 30
    assert out["pool_opening_pt"] + out["split_in_pt"] - out["spent_pt"] == out["remaining_pt"]


def test_pool_on_track_uses_pool_start_across_months_and_computes_pace_sentence():
    free_rows = [
        {
            "date": "2026-09-20",
            "kind": "free",
            "amount_pt": 99_900,
            "my_share_pt": 99_900,
        },  # before pool_start
        {"date": "2026-09-28", "kind": "free", "amount_pt": 30_000, "my_share_pt": 30_000},
        {"date": "2026-10-02", "kind": "free", "amount_pt": 50_000, "my_share_pt": 50_000},
    ]
    today = date(2026, 10, 5)
    track = planner.pool_on_track(free_rows, 300_000, "2026-09-25", today)

    # 2026-09-25 through 2026-10-05 is 11 days; 30-day default pool period adds 19 future days.
    assert track["start_date"] == "2026-09-25"
    assert track["today_date"] == "2026-10-05"
    assert track["days_in_period"] == 30
    assert len(track["days"]) == 11
    assert len(track["future"]) == 19
    assert track["days"][0]["date"] == "2026-09-25"
    assert track["days"][0]["used_pt"] == 0
    assert track["days"][-1]["used_pt"] == 80_000  # includes Sep 28 + Oct 2, excludes Sep 20
    assert track["days"][-1]["pace_pt"] == 300_000 * 11 // 30  # 110,000 pt (1,100 EGP)
    assert track["pace_status"] == "ahead"
    assert track["pace_delta_pt"] == 30_000
    assert "300" in track["pace_sentence_en"] and "ahead" in track["pace_sentence_en"]

    over = planner.pool_on_track(
        [{"date": "2026-10-01", "kind": "free", "amount_pt": 200_000, "my_share_pt": 200_000}],
        300_000,
        "2026-09-25",
        today,
    )
    assert over["pace_status"] == "behind"
    assert "behind" in over["pace_sentence_en"]


def test_empty_pool_and_starting_balance_via_put_pool_start(store):
    web = Client(store)
    start_day = datetime(2026, 9, 25, 10, tzinfo=UTC)
    income_mode(web, at=start_day)

    empty_home = web.get("home", at=start_day)
    assert empty_home["mode"] == "income"
    assert empty_home["pool_state"] == "empty"
    assert empty_home["budget_pt"] == 0
    assert empty_home["formula"]["pool_opening_pt"] == 0

    # Bad starting balance is rejected
    assert web.call("PUT", "/api/pool/start", {"amount": -50}, at=start_day).status == 400
    assert web.call("PUT", "/api/pool/start", {"amount": "oops"}, at=start_day).status == 400

    # Setting a starting balance adds directly to the pool and clears empty state
    res = web.post("pool/start", {"amount": 3000}, method="PUT", at=start_day)
    assert res["ok"] is True
    assert res["pool_opening_pt"] == 300_000

    # Log free spending in Sep and Oct and check pool + on_track on Oct 5
    web.post("entries", {"amount": 100, "note": "قهوة", "date": "2026-09-28"}, at=start_day)
    oct_day = datetime(2026, 10, 5, 12, tzinfo=UTC)
    web.post("entries", {"amount": 200, "note": "أكل", "date": "2026-10-02"}, at=oct_day)

    # Make sure monthly budget is different (8000 EGP) so we prove income mode ignores it.
    web.post("plans/2026-10", {"free": 8000}, method="PUT", at=oct_day)

    home = web.get("home", at=oct_day)
    assert home["pool_state"] == "active"
    assert home["budget_pt"] == 300_000
    assert home["used_pt"] == 30_000
    assert home["remaining_pt"] == 270_000
    assert home["formula"]["pool_opening_pt"] == 300_000
    assert home["formula"]["split_in_pt"] == 0
    assert home["formula"]["spent_pt"] == 30_000
    assert home["formula"]["remaining_pt"] == 270_000
    assert home["formula"]["budget_pt"] == 300_000
    assert home["formula"]["days_in_period"] == 30

    # Pool pace uses pool_start (2026-09-25) and pool budget (300,000), not monthly (800,000 / 31 days)
    track = home["on_track"]
    assert track["start_date"] == "2026-09-25"
    assert track["budget_pt"] == 300_000
    assert track["days"][-1]["used_pt"] == 30_000
    assert track["days"][-1]["pace_pt"] == 300_000 * 11 // 30

    # Switching back and forth to income mode and applying an income split with 0 free leaves pool_state non-empty
    fresh_day = datetime(2026, 11, 1, 10, tzinfo=UTC)
    web.post("settings", {"budget_mode": "monthly"}, method="PATCH", at=fresh_day)
    web.post("settings", {"budget_mode": "income"}, method="PATCH", at=fresh_day)
    assert web.get("home", at=fresh_day)["pool_state"] == "empty"
    income_id, _ = got_paid(web.bot, 1000, at=fresh_day)
    web.post(f"income/{income_id}/split", {"free": 0, "fixed": 1000}, at=fresh_day)
    assert web.get("home", at=fresh_day)["pool_state"] == "active"


def test_spending_pace_unifies_monthly_and_pool_modes():
    rows = [
        {"date": "2026-09-28", "kind": "free", "amount_pt": 30_000, "my_share_pt": 30_000},
        {"date": "2026-10-02", "kind": "free", "amount_pt": 50_000, "my_share_pt": 50_000},
    ]
    today = date(2026, 10, 5)
    assert planner.spending_pace(rows, 300_000, "2026-10", today) == planner.on_track(
        rows, 300_000, "2026-10", today
    )
    assert planner.spending_pace(
        rows, 300_000, "2026-10", today, pool_start="2026-09-25"
    ) == planner.pool_on_track(rows, 300_000, "2026-09-25", today)


def test_income_mode_uses_pool_in_dashboard_and_never_exposes_monthly_budget(store):
    web = Client(store)
    start_day = datetime(2026, 9, 25, 10, tzinfo=UTC)
    oct_day = datetime(2026, 10, 5, 12, tzinfo=UTC)

    # Distinct monthly budget that must never leak into income-mode responses.
    web.post("settings", {"budget": 8765}, method="PATCH", at=start_day)
    web.post("plans/2026-10", {"free": 8765}, method="PUT", at=oct_day)

    income_mode(web, at=start_day)
    web.post("pool/start", {"amount": 3000}, method="PUT", at=start_day)
    web.post("entries", {"amount": 100, "note": "قهوة", "date": "2026-09-28"}, at=start_day)
    web.post(
        "entries",
        {"amount": 200, "note": "أكل", "category": "أكل", "date": "2026-10-02"},
        at=oct_day,
    )

    home = web.get("home", at=oct_day)
    dash = web.get("dashboard", at=oct_day)
    settings = web.get("settings", at=oct_day)
    plan_view = web.get("planner", at=oct_day)
    last_m = web.get("dashboard", query={"range": "last_month"}, at=oct_day)

    assert dash["mode"] == "income"
    assert dash["pool_start"] == "2026-09-25"
    assert (dash["budget_pt"], dash["used_pt"], dash["remaining_pt"]) == (300_000, 30_000, 270_000)
    assert dash["on_track"] == home["on_track"]

    assert settings["budget_mode"] == "income"
    assert settings["budget_pt"] is None
    assert (settings["pool_start"], settings["pool_opening_pt"]) == ("2026-09-25", 300_000)
    assert plan_view["plan"] is None

    for name, payload in (
        ("home", home),
        ("dashboard", dash),
        ("settings", settings),
        ("planner", plan_view),
        ("last_month", last_m),
    ):
        assert "876500" not in json.dumps(payload), f"monthly budget leaked in {name}"


def test_on_track_and_pool_on_track_support_custom_pace_start():
    # Monthly mode with spending before Oct 10 subtracted from remaining budget across Oct 10..31 (22 days)
    rows = [
        {"date": "2026-10-02", "kind": "free", "amount_pt": 150_000, "my_share_pt": 150_000},
        {"date": "2026-10-08", "kind": "free", "amount_pt": 50_000, "my_share_pt": 50_000},
        {"date": "2026-10-12", "kind": "free", "amount_pt": 100_000, "my_share_pt": 100_000},
    ]
    today = date(2026, 10, 15)
    track = planner.on_track(rows, 1_000_000, "2026-10", today, pace_start="2026-10-10")
    assert track["start_date"] == "2026-10-10"
    assert track["default_start_date"] == "2026-10-01"
    assert track["custom_start"] is True
    assert track["budget_pt"] == 800_000
    assert track["days_in_period"] == 22
    assert len(track["days"]) == 6
    assert track["days"][0]["used_pt"] == 0
    assert track["days"][-1]["used_pt"] == 100_000
    assert track["days"][-1]["pace_pt"] == 800_000 * 6 // 22

    # Out-of-range or invalid custom dates fall back to default month start
    for bad in ("2026-09-15", "2026-10-01", "2026-10-20", "bad-date"):
        fb = planner.on_track(rows, 1_000_000, "2026-10", today, pace_start=bad)
        assert (
            fb["start_date"] == "2026-10-01"
            and fb["custom_start"] is False
            and fb["budget_pt"] == 1_000_000
        )

    # Income mode pool pace from custom date after pool_start
    pool_rows = [
        {"date": "2026-09-28", "kind": "free", "amount_pt": 50_000, "my_share_pt": 50_000},
        {"date": "2026-10-03", "kind": "free", "amount_pt": 40_000, "my_share_pt": 40_000},
    ]
    p_track = planner.pool_on_track(
        pool_rows, 300_000, "2026-09-25", date(2026, 10, 5), pace_start="2026-10-01"
    )
    assert p_track["start_date"] == "2026-10-01"
    assert p_track["default_start_date"] == "2026-09-25"
    assert p_track["custom_start"] is True
    assert p_track["budget_pt"] == 250_000
    assert p_track["days_in_period"] == 30
    assert len(p_track["days"]) == 5
    assert p_track["days"][-1]["used_pt"] == 40_000


def test_settings_pace_start_updates_home_and_dashboard(store):
    web = Client(store)
    oct_15 = datetime(2026, 10, 15, 12, tzinfo=UTC)
    web.post("settings", {"budget": 10000}, method="PATCH", at=oct_15)
    web.post("entries", {"amount": 2000, "note": "أكل", "date": "2026-10-05"}, at=oct_15)
    web.post("entries", {"amount": 500, "note": "قهوة", "date": "2026-10-12"}, at=oct_15)

    assert web.call("PATCH", "/api/settings", {"pace_start": "2026-02-30"}, at=oct_15).status == 400

    web.post("settings", {"pace_start": "2026-10-10"}, method="PATCH", at=oct_15)
    assert web.get("settings", at=oct_15)["pace_start"] == "2026-10-10"

    home = web.get("home", at=oct_15)
    dash = web.get("dashboard", at=oct_15)
    assert home["pace_start"] == "2026-10-10"
    assert home["on_track"]["start_date"] == "2026-10-10"
    assert home["on_track"]["custom_start"] is True
    assert home["on_track"]["budget_pt"] == 800_000
    assert home["on_track"]["days"][-1]["used_pt"] == 50_000
    assert dash["on_track"] == home["on_track"]

    web.post("settings", {"pace_start": ""}, method="PATCH", at=oct_15)
    reset_home = web.get("home", at=oct_15)
    assert reset_home["pace_start"] == ""
    assert reset_home["on_track"]["custom_start"] is False
    assert reset_home["on_track"]["start_date"] == "2026-10-01"
