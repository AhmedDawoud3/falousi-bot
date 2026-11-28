"""Tests for Slice 5: purchase time (`HH:MM`) on entries, receipts, parser, and sorting."""

import json
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from falousi import auth, parser, planner, webapi
from falousi.capture.parser import ParseResult
from falousi.capture.readers import ScreenshotResult
from falousi.core import Core, Settings
from falousi.domain import dates
from falousi.storage.store import transaction_row

NOW = datetime(2026, 10, 15, 12, 0, tzinfo=UTC)


def _api(store):
    secret = "test-secret"
    core = Core(store, lambda *_a, **_k: parser.UNKNOWN, Settings())
    return webapi.WebApi(core, secret, "https://x", None), secret


def _call(api, secret, method, path, payload=None, query=None, now=NOW):
    headers = {
        "origin": "https://x",
        "content-type": "application/json",
        "cookie": auth.session_cookie(secret, now).split(";")[0],
    }
    body = json.dumps(payload).encode() if payload is not None else b""
    resp = api.handle(method, path, query or {}, headers, body, now)
    return resp.status, json.loads(resp.body) if resp.body else None


def test_parse_result_accepts_valid_time_and_rejects_bad():
    base = {
        "intent": "add",
        "items": [{"amount": 50, "note": "coffee", "kind": "free", "category": "", "goal": None}],
        "account": None,
        "to_account": None,
        "trade": None,
        "date_offset_days": 0,
        "confidence": "high",
    }
    assert ParseResult.model_validate(base).time is None
    assert ParseResult.model_validate(base | {"time": None}).time is None
    assert ParseResult.model_validate(base | {"time": "00:00"}).time == "00:00"
    assert ParseResult.model_validate(base | {"time": "23:59"}).time == "23:59"
    for bad in ("24:00", "9:30", "12:60", "noon", ""):
        with pytest.raises(ValidationError):
            ParseResult.model_validate(base | {"time": bad})


def test_add_and_edit_entry_validate_time_and_default_to_cairo(store):
    api, secret = _api(store)

    status, _ = _call(
        api, secret, "POST", "/api/entries", {"amount": 50, "note": "tea", "time": "24:00"}
    )
    assert status == 400
    status, _ = _call(
        api, secret, "POST", "/api/entries", {"amount": 50, "note": "tea", "time": "9:00"}
    )
    assert status == 400
    status, _ = _call(
        api, secret, "POST", "/api/entries", {"amount": 50, "note": "tea", "time": "abc"}
    )
    assert status == 400

    status, created = _call(api, secret, "POST", "/api/entries", {"amount": 50, "note": "coffee"})
    assert status == 200
    expected_cairo = dates.local_time(NOW.isoformat())
    assert created["entry"]["time"] == expected_cairo
    row = store.get("transactions", created["entry"]["id"])
    assert row["time"] == expected_cairo

    status, custom = _call(
        api, secret, "POST", "/api/entries", {"amount": 70, "note": "lunch", "time": "14:25"}
    )
    assert status == 200
    assert custom["entry"]["time"] == "14:25"

    row_id = custom["entry"]["id"]
    for bad in ("24:00", "9:00", "abc", ""):
        status, _ = _call(api, secret, "PATCH", f"/api/entries/{row_id}", {"time": bad})
        assert status == 400

    status, _ = _call(api, secret, "PATCH", f"/api/entries/{row_id}", {"time": "08:05"})
    assert status == 200
    assert store.get("transactions", row_id)["time"] == "08:05"


def test_entry_view_time_falls_back_to_logged_for_old_rows():
    old_row = transaction_row(
        NOW,
        "old1",
        date="2026-10-15",
        amount_pt=5000,
        my_share_pt=5000,
        kind="free",
        source="form",
        channel="web",
        message_id="m1",
        account="cash",
    )
    old_row.pop("time", None)
    view = webapi.entry_view(old_row)
    assert view["time"] == dates.local_time(NOW.isoformat())

    row_with_time = old_row | {"time": "09:15"}
    assert webapi.entry_view(row_with_time)["time"] == "09:15"


def test_home_recent_and_entries_sort_by_date_and_time_desc(store):
    api, secret = _api(store)
    rows = [
        ("r1", NOW + timedelta(minutes=1), "2026-10-15", "21:00", "dinner"),
        ("r2", NOW + timedelta(minutes=2), "2026-10-15", "08:30", "breakfast"),
        ("r3", NOW + timedelta(minutes=3), "2026-10-14", "23:59", "late"),
        ("r4", NOW + timedelta(minutes=4), "2026-10-15", "", "lunch"),
    ]
    for sid, ts, day, when, note in rows:
        row = transaction_row(
            ts,
            sid,
            date=day,
            time=when,
            amount_pt=5000,
            my_share_pt=5000,
            kind="free",
            note=note,
            source="form",
            channel="web",
            message_id=sid,
            account="cash",
        )
        store.add_transactions([row])

    status, entries_body = _call(api, secret, "GET", "/api/entries", query={"month": "2026-10"})
    assert status == 200
    assert [e["note"] for e in entries_body["entries"]] == ["dinner", "lunch", "breakfast", "late"]

    status, home_body = _call(api, secret, "GET", "/api/home")
    assert status == 200
    assert [e["note"] for e in home_body["recent"]] == ["dinner", "lunch", "breakfast", "late"]


def test_text_and_receipt_populate_purchase_time(store):
    parsed = ParseResult(
        intent="add",
        items=[{"amount": 60, "note": "coffee", "kind": "free", "category": "", "goal": None}],
        account=None,
        to_account=None,
        trade=None,
        date_offset_days=0,
        confidence="high",
        time="09:40",
    )
    core = Core(store, lambda *_a, **_k: parsed, Settings())
    core.handle_text("coffee 60 at 9:40", "text", "telegram", "m1", NOW)
    txns = store.rows("transactions", "deleted eq false")
    assert len(txns) == 1
    assert txns[0]["time"] == "09:40"

    shot = ScreenshotResult(
        doc_type="receipt",
        holdings=[],
        balance=None,
        receipt_amount=150,
        receipt_merchant="Market",
        receipt_date="2026-10-15",
        receipt_time="19:45",
        confidence="high",
    )
    core.handle_screenshot(shot, "telegram", "m2", NOW)
    txns = store.rows("transactions", "deleted eq false")
    receipt_row = next(r for r in txns if r.get("message_id") == "m2")
    assert receipt_row["time"] == "19:45"

    sms_row = transaction_row(
        NOW,
        "sms1",
        date="2026-10-15",
        time="12:00",
        amount_pt=25000,
        my_share_pt=25000,
        kind="free",
        note="card",
        source="sms",
        channel="telegram",
        message_id="sms1",
        account="cash",
    )
    store.add_transactions([sms_row])
    attach_shot = ScreenshotResult(
        doc_type="receipt",
        holdings=[],
        balance=None,
        receipt_amount=250,
        receipt_merchant="Cafe",
        receipt_date="2026-10-15",
        receipt_time="20:15",
        confidence="high",
    )
    core.handle_screenshot(attach_shot, "telegram", "m3", NOW)
    updated_sms = store.get("transactions", sms_row["RowKey"])
    assert updated_sms["time"] == "20:15"


def test_day_groups_computes_per_day_free_total_pure():
    rows = [
        {"date": "2026-10-15", "kind": "free", "amount_pt": 15000, "my_share_pt": 10000},
        {"date": "2026-10-15", "kind": "fixed", "amount_pt": 50000, "my_share_pt": 50000},
        {"date": "2026-10-15", "kind": "income", "amount_pt": 100000, "my_share_pt": 100000},
        {"date": "2026-10-14", "kind": "free", "amount_pt": 2500, "my_share_pt": 2500},
        {"date": "2026-10-14", "kind": "free", "amount_pt": 7500, "my_share_pt": 5000},
    ]
    assert planner.day_groups(rows) == [
        {"date": "2026-10-15", "free_pt": 10000, "count": 3},
        {"date": "2026-10-14", "free_pt": 7500, "count": 2},
    ]


def test_entries_endpoint_returns_day_free_totals_and_time_order(store):
    api, secret = _api(store)
    rows = [
        ("d1", NOW + timedelta(minutes=1), "2026-10-15", "09:00", "free", 10000, 6000, "فطار"),
        ("d2", NOW + timedelta(minutes=2), "2026-10-15", "18:30", "free", 4000, 4000, "عشا"),
        ("d3", NOW + timedelta(minutes=3), "2026-10-15", "12:00", "fixed", 50000, 50000, "اشتراك"),
        ("d4", NOW + timedelta(minutes=4), "2026-10-14", "21:00", "free", 3000, 3000, "قهوة"),
    ]
    for sid, ts, day, when, kind, amt, mine, note in rows:
        store.add_transactions(
            [
                transaction_row(
                    ts,
                    sid,
                    date=day,
                    time=when,
                    amount_pt=amt,
                    my_share_pt=mine,
                    kind=kind,
                    note=note,
                    source="form",
                    channel="web",
                    message_id=sid,
                    account="cash",
                )
            ]
        )

    status, body = _call(api, secret, "GET", "/api/entries", query={"month": "2026-10"})
    assert status == 200
    assert [e["note"] for e in body["entries"]] == ["عشا", "اشتراك", "فطار", "قهوة"]
    assert body["days"] == [
        {"date": "2026-10-15", "free_pt": 10000, "count": 3},
        {"date": "2026-10-14", "free_pt": 3000, "count": 1},
    ]
