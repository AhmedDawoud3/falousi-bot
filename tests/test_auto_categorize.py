"""Tests for Slice 6: rule-first + closed-model categorization, per-entry and bulk with undo."""

import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from pydantic import ValidationError

from falousi import auth, parser, policy, webapi
from falousi.core import Core, Settings
from falousi.store import transaction_row

NOW = datetime(2026, 10, 15, 12, 0, tzinfo=UTC)


def _setup(store, categorize=None):
    core = Core(store, lambda *_a, **_k: parser.UNKNOWN, Settings(), categorize=categorize)
    api = webapi.WebApi(core, "test-secret", "https://x", None)
    return core, api


def _call(api, method, path, payload=None, now=NOW):
    headers = {
        "origin": "https://x",
        "content-type": "application/json",
        "cookie": auth.session_cookie("test-secret", now).split(";")[0],
    }
    body = json.dumps(payload).encode() if payload is not None else b""
    resp = api.handle(method, path, {}, headers, body, now)
    return resp.status, json.loads(resp.body) if resp.body else None


def test_rules_beat_model_for_lessons_habits_and_exact_past_note(store):
    calls = []

    def model_cat(**kwargs):
        calls.append(kwargs)
        return "قهوة"

    core, _ = _setup(store, categorize=model_cat)
    core.category("قهوة")
    core.category("أكل بره")
    core.category("بقالة")

    # 1. Exact past note (single historical row, below HABIT_MIN)
    single = transaction_row(
        NOW - timedelta(days=5),
        "p1",
        date="2026-10-10",
        amount_pt=12000,
        my_share_pt=12000,
        kind="free",
        category="بقالة",
        category_source="owner",
        note="artisanal bakery",
        source="form",
        channel="web",
        message_id="p1",
        account="cash",
    )
    store.add_transactions([single])
    assert core.suggest_category({"note": "Artisanal Bakery", "kind": "free"}) == "بقالة"
    assert calls == []

    # 2. Habit (>= HABIT_MIN rows)
    h1 = transaction_row(
        NOW - timedelta(days=3),
        "h1",
        date="2026-10-12",
        amount_pt=15000,
        my_share_pt=15000,
        kind="free",
        category="أكل بره",
        category_source="owner",
        note="subway",
        source="form",
        channel="web",
        message_id="h1",
        account="cash",
    )
    h2 = transaction_row(
        NOW - timedelta(days=2),
        "h2",
        date="2026-10-13",
        amount_pt=16000,
        my_share_pt=16000,
        kind="free",
        category="أكل بره",
        category_source="owner",
        note="subway",
        source="form",
        channel="web",
        message_id="h2",
        account="cash",
    )
    store.add_transactions([h1, h2])
    core.bust_caches()
    assert core.suggest_category({"note": "Subway", "kind": "free"}) == "أكل بره"
    assert calls == []

    # 3. Lesson overrides older habit on the same note
    store.merge(
        "lessons",
        policy.normalize("subway"),
        {"note": "subway", "was": "", "category": "قهوة", "kind": "free", "count": 1, "updated_utc": NOW.isoformat()},
    )
    core.bust_caches()
    assert core.suggest_category({"note": "subway", "kind": "free"}) == "قهوة"
    assert calls == []


def test_model_fallback_and_invalid_output_returns_empty(store):
    responses = iter(["MadeUp › Invalid", "قهوة"])
    calls = []

    def model_cat(**kwargs):
        calls.append(kwargs)
        return next(responses)

    core, _ = _setup(store, categorize=model_cat)
    core.category("قهوة")

    row = transaction_row(
        NOW,
        "m1",
        date="2026-10-15",
        amount_pt=8000,
        my_share_pt=8000,
        kind="free",
        category="",
        category_source="",
        note="mystery espresso",
        source="form",
        channel="web",
        message_id="m1",
        account="cash",
    )
    store.add_transactions([row])

    # Invalid output from model must be rejected to ""
    assert core.suggest_category(row) == ""
    assert len(calls) == 1

    # Valid output from category tree succeeds on enrich_entry and sets category_source="ai"
    res = core.enrich_entry(row["RowKey"], NOW)
    assert res["updated"] is True
    saved = store.get("transactions", row["RowKey"])
    assert saved["category"] == "قهوة"
    assert saved["category_source"] == "ai"


def test_per_entry_categorize_suggests_without_saving_and_edit_sets_owner(store):
    core, api = _setup(store, categorize=lambda **_k: "قهوة")
    core.category("قهوة")

    row = transaction_row(
        NOW,
        "s1",
        date="2026-10-15",
        amount_pt=5000,
        my_share_pt=5000,
        kind="free",
        category="",
        category_source="",
        note="special latte",
        source="form",
        channel="web",
        message_id="s1",
        account="cash",
    )
    store.add_transactions([row])

    status, body = _call(api, "POST", f"/api/entries/{row['RowKey']}/categorize")
    assert status == 200
    assert body["category"] == "قهوة"
    assert store.get("transactions", row["RowKey"])["category"] == ""

    status, _ = _call(api, "PATCH", f"/api/entries/{row['RowKey']}", {"category": body["category"]})
    assert status == 200
    saved = store.get("transactions", row["RowKey"])
    assert saved["category"] == "قهوة"
    assert saved["category_source"] == "owner"


def test_bulk_categorize_respects_month_and_owner_and_undo_restores(store):
    core, api = _setup(store, categorize=lambda **_k: "قهوة")
    core.category("قهوة")
    core.category("أكل بره")

    past_match = transaction_row(
        NOW - timedelta(days=2),
        "hist1",
        date="2026-10-13",
        amount_pt=3000,
        my_share_pt=3000,
        kind="free",
        category="أكل بره",
        category_source="owner",
        note="koshary",
        source="form",
        channel="web",
        message_id="hist1",
        account="cash",
    )
    uncat_rule = transaction_row(
        NOW,
        "u1",
        date="2026-10-15",
        amount_pt=3500,
        my_share_pt=3500,
        kind="free",
        category="",
        category_source="",
        note="Koshary",
        source="form",
        channel="web",
        message_id="u1",
        account="cash",
    )
    uncat_ai = transaction_row(
        NOW + timedelta(seconds=1),
        "u2",
        date="2026-10-15",
        amount_pt=6000,
        my_share_pt=6000,
        kind="free",
        category="",
        category_source="",
        note="unknown drink",
        source="form",
        channel="web",
        message_id="u2",
        account="cash",
    )
    fixed_row = transaction_row(
        NOW + timedelta(seconds=2),
        "fx1",
        date="2026-10-15",
        amount_pt=50000,
        my_share_pt=50000,
        kind="fixed",
        category="",
        category_source="",
        note="rent",
        source="form",
        channel="web",
        message_id="fx1",
        account="cash",
    )
    owner_empty = transaction_row(
        NOW + timedelta(seconds=3),
        "own1",
        date="2026-10-15",
        amount_pt=4000,
        my_share_pt=4000,
        kind="free",
        category="",
        category_source="owner",
        note="owner left blank",
        source="form",
        channel="web",
        message_id="own1",
        account="cash",
    )
    other_month = transaction_row(
        NOW - timedelta(days=25),
        "sep1",
        date="2026-09-20",
        amount_pt=4500,
        my_share_pt=4500,
        kind="free",
        category="",
        category_source="",
        note="september latte",
        source="form",
        channel="web",
        message_id="sep1",
        account="cash",
    )
    store.add_transactions([past_match, uncat_rule, uncat_ai, fixed_row, owner_empty, other_month])

    status, bulk = _call(api, "POST", "/api/entries/categorize", {"month": "2026-10"})
    assert status == 200
    assert bulk["count"] == 2
    assert bulk["undo"]["changes"] == 2
    run_id = bulk["undo"]["run_id"]

    assert store.get("transactions", uncat_rule["RowKey"])["category"] == "أكل بره"
    assert store.get("transactions", uncat_rule["RowKey"])["category_source"] == "ai"
    assert store.get("transactions", uncat_ai["RowKey"])["category"] == "قهوة"
    assert store.get("transactions", uncat_ai["RowKey"])["category_source"] == "ai"
    assert store.get("transactions", fixed_row["RowKey"])["category"] == ""
    assert store.get("transactions", owner_empty["RowKey"])["category"] == ""
    assert store.get("transactions", other_month["RowKey"])["category"] == ""

    status, undone = _call(api, "POST", f"/api/runs/{run_id}/undo")
    assert status == 200
    assert undone["undone"] == 2
    assert store.get("transactions", uncat_rule["RowKey"])["category"] == ""
    assert store.get("transactions", uncat_rule["RowKey"])["category_source"] == ""
    assert store.get("transactions", uncat_ai["RowKey"])["category"] == ""
    assert store.get("transactions", uncat_ai["RowKey"])["category_source"] == ""


def test_parser_categorize_entry_handles_valid_and_validation_error():
    class FakeClient:
        def __init__(self, outcome):
            self.outcome = outcome
            self.chat = SimpleNamespace(completions=SimpleNamespace(parse=self._parse))

        def _parse(self, **_kwargs):
            if isinstance(self.outcome, Exception):
                raise self.outcome
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(parsed=self.outcome))],
                usage=SimpleNamespace(prompt_tokens=1, completion_tokens=1, total_tokens=2),
            )

    assert parser.categorize_entry(FakeClient(parser.CategoryChoice(category="قهوة")), "dep", "latte", categories=["قهوة"]) == "قهوة"
    try:
        parser.CategoryChoice.model_validate({})
    except ValidationError as exc:
        err = exc
    assert parser.categorize_entry(FakeClient(err), "dep", "latte", categories=["قهوة"]) == ""
    assert parser.categorize_entry(FakeClient(None), "dep", "latte", categories=["قهوة"]) == ""
