"""Tests for Slice 6: rule-first + closed-model categorization, per-entry and bulk with undo."""

import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from pydantic import ValidationError

from falousi import auth, parser, webapi
from falousi.core import Core, Settings
from falousi.domain import policy
from falousi.storage.store import transaction_row

NOW = datetime(2026, 10, 15, 12, 0, tzinfo=UTC)


def _setup(store, categorize=None, fit_category=None):
    core = Core(
        store,
        lambda *_a, **_k: parser.UNKNOWN,
        Settings(),
        categorize=categorize,
        fit_category=fit_category,
    )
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


def test_lesson_beats_model(store):
    calls = []

    def model_cat(**kwargs):
        calls.append(kwargs)
        return "قهوة"

    core, _ = _setup(store, categorize=model_cat)
    core.category("قهوة")
    core.category("أكل بره")
    core.category("بقالة")

    # Habits and past notes no longer short-circuit the model; only lessons do.
    # A lesson on the exact note wins over the model
    store.merge(
        "lessons",
        policy.normalize("subway"),
        {
            "note": "subway",
            "was": "",
            "category": "قهوة",
            "kind": "free",
            "count": 1,
            "updated_utc": NOW.isoformat(),
        },
    )
    core.bust_caches()
    assert core.suggest_category({"note": "subway", "kind": "free"}) == "قهوة"
    assert calls == []


def test_model_fallback_and_invalid_output_returns_empty(store):
    responses = iter(["› / >", "مواصلات › تاكسي", "قهوة"])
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

    # Separator-only / blank output from model is rejected to ""
    assert core.suggest_category(row) == ""
    assert len(calls) == 1

    # Clean new Arabic category path is allowed when nothing existing fits
    assert core.suggest_category(row) == "مواصلات › تاكسي"

    # Valid output from existing category tree succeeds on enrich_entry and sets category_source="ai"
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
    store.merge(
        "lessons",
        policy.normalize("koshary"),
        {
            "note": "koshary",
            "was": "",
            "category": "أكل بره",
            "kind": "free",
            "count": 1,
            "updated_utc": NOW.isoformat(),
        },
    )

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
    assert bulk["count"] == 3
    assert bulk["undo"]["changes"] == 3
    run_id = bulk["undo"]["run_id"]

    assert store.get("transactions", uncat_rule["RowKey"])["category"] == "أكل بره"
    assert store.get("transactions", uncat_rule["RowKey"])["category_source"] == "rule"
    assert store.get("transactions", uncat_ai["RowKey"])["category"] == "قهوة"
    assert store.get("transactions", uncat_ai["RowKey"])["category_source"] == "ai"
    assert store.get("transactions", fixed_row["RowKey"])["category"] == "قهوة"
    assert store.get("transactions", fixed_row["RowKey"])["category_source"] == "ai"
    assert store.get("transactions", owner_empty["RowKey"])["category"] == ""
    assert store.get("transactions", other_month["RowKey"])["category"] == ""

    status, undone = _call(api, "POST", f"/api/runs/{run_id}/undo")
    assert status == 200
    assert undone["undone"] == 3
    assert store.get("transactions", uncat_rule["RowKey"])["category"] == ""
    assert store.get("transactions", uncat_rule["RowKey"])["category_source"] == ""
    assert store.get("transactions", uncat_ai["RowKey"])["category"] == ""
    assert store.get("transactions", uncat_ai["RowKey"])["category_source"] == ""
    assert store.get("transactions", fixed_row["RowKey"])["category"] == ""
    assert store.get("transactions", fixed_row["RowKey"])["category_source"] == ""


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

    assert (
        parser.categorize_entry(FakeClient(parser.CategoryChoice(category="قهوة")), "dep", "latte")
        == "قهوة"
    )
    try:
        parser.CategoryChoice.model_validate({})
    except ValidationError as exc:
        err = exc
    assert parser.categorize_entry(FakeClient(err), "dep", "latte") == ""
    assert parser.categorize_entry(FakeClient(None), "dep", "latte") == ""


def test_ai_categorized_rows_do_not_poison_habits_or_past_note_lookup(store):
    calls = []

    def model_cat(**kwargs):
        calls.append(kwargs["note"])
        return "مواصلات › أوبر"

    core, _ = _setup(store, categorize=model_cat)
    # Seed 3 prior AI-categorized rows wrongly put under Food & Beverages.
    for idx in range(3):
        store.add_transactions(
            [
                transaction_row(
                    NOW - timedelta(days=idx + 1),
                    f"ai{idx}",
                    date="2026-10-12",
                    amount_pt=5000,
                    my_share_pt=5000,
                    kind="free",
                    category="أكل ومشروبات",
                    category_source="ai",
                    note="مشوار أوبر",
                    source="form",
                    channel="web",
                    message_id=f"ai{idx}",
                    account="cash",
                )
            ]
        )

    assert policy.habits(store.rows("transactions", "deleted eq false")) == []
    assert (
        core.suggest_category({"note": "مشوار أوبر", "kind": "free", "amount_pt": 6000})
        == "مواصلات › أوبر"
    )
    assert calls == ["مشوار أوبر"]


def test_suggest_category_sends_matching_only_examples_context_and_empty_tree(store):
    captured = []

    def model_cat(**kwargs):
        captured.append(kwargs)
        return "صحة › جيم"

    core, _ = _setup(store, categorize=model_cat)
    # Seed frequent unrelated coffee habits, plus parent & leaf categories when present.
    for idx in range(4):
        store.add_transactions(
            [
                transaction_row(
                    NOW - timedelta(days=idx + 1),
                    f"cof{idx}",
                    date="2026-10-11",
                    amount_pt=5000,
                    my_share_pt=5000,
                    kind="free",
                    category="أكل › قهوة",
                    category_source="owner",
                    note="قهوة",
                    source="form",
                    channel="web",
                    message_id=f"cof{idx}",
                    account="cash",
                )
            ]
        )

    # Works even with completely empty categories table and never leaks unrelated coffee habits.
    rec = json.dumps({"v": 2, "lines": [{"name": "اشتراك شهري"}]})
    out = core.suggest_category(
        {
            "note": "اشتراك الجيم",
            "kind": "fixed",
            "amount_pt": 40000,
            "merchant": "Gold Gym",
            "receipt": rec,
        }
    )
    assert out == "صحة › جيم"
    assert len(captured) == 1
    assert captured[0]["examples"] == []
    assert captured[0]["kind"] == "fixed"
    assert captured[0]["amount"] == 400.0
    assert captured[0]["items"] == ("اشتراك شهري",)

    # With categories populated, nothing about the tree reaches the blind proposal step.
    core.category("أكل › قهوة › بن")
    core.suggest_category({"note": "بن برازيلي", "kind": "free", "amount_pt": 15000})
    assert "categories" not in captured[-1]


def test_per_entry_categorize_uses_unsaved_draft_fields_without_saving(store):
    seen = []

    def model_cat(**kwargs):
        seen.append((kwargs["note"], kwargs["merchant"], kwargs["kind"]))
        return "مواصلات › تاكسي"

    _, api = _setup(store, categorize=model_cat)
    row = transaction_row(
        NOW,
        "dr1",
        date="2026-10-15",
        amount_pt=6000,
        my_share_pt=6000,
        kind="free",
        category="",
        category_source="",
        note="مشوار",
        source="form",
        channel="web",
        message_id="dr1",
        account="cash",
    )
    store.add_transactions([row])

    status, body = _call(
        api,
        "POST",
        f"/api/entries/{row['RowKey']}/categorize",
        {"note": "تاكسي للجامعة", "merchant": "Careem", "kind": "fixed"},
    )
    assert status == 200
    assert body["category"] == "مواصلات › تاكسي"
    assert seen == [("تاكسي للجامعة", "Careem", "fixed")]
    assert store.get("transactions", row["RowKey"])["note"] == "مشوار"


def test_bulk_categorize_records_lessons_and_respects_ai_cap(store, monkeypatch):
    calls = []
    core, api = _setup(store, categorize=lambda **kw: calls.append(kw) or "مواصلات")
    r1 = transaction_row(
        NOW,
        "bk1",
        date="2026-10-15",
        amount_pt=7000,
        my_share_pt=7000,
        kind="free",
        category="أكل ومشروبات",
        category_source="ai",
        note="تاكسي المطار",
        source="form",
        channel="web",
        message_id="bk1",
        account="cash",
    )
    store.add_transactions([r1])
    status, res = _call(
        api,
        "POST",
        "/api/entries/bulk",
        {"action": "categorize", "ids": [r1["RowKey"]], "category": "مواصلات"},
    )
    assert status == 200 and res["count"] == 1
    assert store.get("lessons", policy.normalize("تاكسي المطار"))["category"] == "مواصلات"

    # When over AI monthly cap, model call is skipped.
    monkeypatch.setenv("AI_MONTHLY_CAP_USD", "0")
    r2 = transaction_row(
        NOW,
        "bk2",
        date="2026-10-15",
        amount_pt=9000,
        my_share_pt=9000,
        kind="free",
        category="",
        category_source="",
        note="شيء جديد",
        source="form",
        channel="web",
        message_id="bk2",
        account="cash",
    )
    assert core.suggest_category(r2, now=NOW) == ""
    assert calls == []


def test_save_receipt_respects_variable_merchant_rule_mode(store):
    from falousi.capture.readers import ScreenshotResult

    store.merge(
        "merchants",
        "وفرها",
        {
            "name": "وفرها",
            "category": "أكل › قهوة",
            "category_counts": json.dumps({"أكل › قهوة": 2, "أكل › مطاعم": 2}, ensure_ascii=False),
            "rule_mode": "variable",
            "count": 4,
        },
    )
    bot = _setup(store)[0]
    bot._config()
    shot = ScreenshotResult(
        doc_type="receipt",
        holdings=[],
        balance=None,
        receipt_amount=140.0,
        receipt_merchant="وفرها",
        receipt_store_type="مطعم",
        receipt_note="كشري",
        receipt_lines=[],
        receipt_category="أكل › مطاعم",
        trade=None,
        confidence="high",
    )
    bot.handle_screenshot(shot, "telegram", "rec-var-1", NOW)
    saved = store.rows("transactions", "deleted eq false")[0]
    assert saved["category"] == "أكل › مطاعم"


def _fit_core(store, fit, propose=lambda **_k: "تاكسي"):
    return Core(
        store, lambda *_a, **_k: parser.UNKNOWN, Settings(), categorize=propose, fit_category=fit
    )


def test_two_step_proposal_never_sees_tree_and_fit_gets_tree_with_counts(store):
    proposed, fitted = [], []

    def propose(**kw):
        proposed.append(kw)
        return "تاكسي"

    def fit(**kw):
        fitted.append(kw)
        return "مواصلات › تاكسي"

    core = _fit_core(store, fit, propose)
    store.add_transactions(
        [
            transaction_row(
                NOW,
                f"t{i}",
                date="2026-10-10",
                amount_pt=5000,
                my_share_pt=5000,
                kind="free",
                category="مواصلات",
                category_source="owner",
                note=f"x{i}",
                source="form",
                channel="web",
                message_id=f"t{i}",
                account="cash",
            )
            for i in range(3)
        ]
    )
    core.category("مواصلات")
    out = core.suggest_category({"note": "أوبر المطار", "kind": "free"})
    assert out == "مواصلات › تاكسي"
    assert "categories" not in proposed[0]
    assert fitted[0]["label"] == "تاكسي"
    assert fitted[0]["tree"] == [("مواصلات", 3)]


def test_fit_result_reuses_existing_spelling_or_creates_clean_new_path(store):
    answers = iter(["  مواصلات  ", "فواتير › إنترنت", "› / >"])
    core = _fit_core(store, lambda **_k: next(answers))
    core.category("مواصلات")
    row = {"note": "رحلة", "kind": "free"}
    assert core.suggest_category(row) == "مواصلات"
    assert core.suggest_category(row) == "فواتير › إنترنت"
    assert core.suggest_category(row) == ""


def test_past_habits_no_longer_short_circuit_the_model(store):
    calls = []
    core = _fit_core(store, lambda **k: "أكل › قهوة", propose=lambda **k: calls.append(k) or "قهوة")
    for i in range(3):
        store.add_transactions(
            [
                transaction_row(
                    NOW,
                    f"h{i}",
                    date="2026-10-10",
                    amount_pt=5000,
                    my_share_pt=5000,
                    kind="free",
                    category="مشروبات",
                    category_source="owner",
                    note="قهوة",
                    source="form",
                    channel="web",
                    message_id=f"h{i}",
                    account="cash",
                )
            ]
        )
    core.bust_caches()
    assert core.suggest_category({"note": "قهوة", "kind": "free"}) == "أكل › قهوة"
    assert len(calls) == 1


def test_auto_merchant_does_not_short_circuit_suggest_category_only_explicit_rules_do(store):
    calls = []
    core, _ = _setup(store, categorize=lambda **kw: calls.append(kw) or "مواصلات › تاكسي")
    store.merge(
        "merchants",
        "autom",
        {"name": "AutoM", "rule_mode": "auto", "category": "أكل › مطاعم", "count": 2},
    )
    store.merge(
        "merchants",
        "fixedm",
        {"name": "FixedM", "rule_mode": "fixed", "category": "صحة › جيم", "count": 2},
    )
    store.merge(
        "merchants",
        "varm",
        {
            "name": "VarM",
            "rule_mode": "variable",
            "category": "أكل › مطاعم",
            "amount_rules": json.dumps(
                [{"pt": 8500, "category": "أكل › قهوة", "kind": "free", "note": "قهوة"}],
                ensure_ascii=False,
            ),
        },
    )

    assert (
        core.suggest_category(
            {
                "note": "رحلة",
                "merchant": "AutoM",
                "merchant_key": "autom",
                "kind": "free",
                "amount_pt": 5000,
            }
        )
        == "مواصلات › تاكسي"
    )
    assert len(calls) == 1

    assert (
        core.suggest_category(
            {
                "note": "اشتراك",
                "merchant": "FixedM",
                "merchant_key": "fixedm",
                "kind": "free",
                "amount_pt": 40000,
            }
        )
        == "صحة › جيم"
    )
    assert len(calls) == 1

    assert (
        core.suggest_category(
            {
                "note": "مشروب",
                "merchant": "VarM",
                "merchant_key": "varm",
                "kind": "free",
                "amount_pt": 8500,
            }
        )
        == "أكل › قهوة"
    )
    assert len(calls) == 1

    assert (
        core.suggest_category(
            {
                "note": "مشوار",
                "merchant": "VarM",
                "merchant_key": "varm",
                "kind": "free",
                "amount_pt": 20000,
            }
        )
        == "مواصلات › تاكسي"
    )
    assert len(calls) == 2


def test_explicit_categorize_endpoints_force_ai_past_merchants_lessons_and_habits(
    store, monkeypatch
):
    propose_calls, fit_calls = [], []

    def propose(**kw):
        propose_calls.append(kw)
        return "مواصلات › أوبر"

    def fit(**kw):
        fit_calls.append(kw)
        return "مواصلات › أوبر"

    core, api = _setup(store, categorize=propose, fit_category=fit)
    store.merge(
        "merchants",
        "uber",
        {"name": "Uber", "rule_mode": "fixed", "category": "أكل › مطاعم", "count": 3},
    )
    store.merge(
        "lessons",
        policy.normalize("أوبر للمطار"),
        {
            "note": "أوبر للمطار",
            "was": "",
            "category": "أكل › مطاعم",
            "kind": "free",
            "count": 2,
            "updated_utc": NOW.isoformat(),
        },
    )
    for idx in range(3):
        store.add_transactions(
            [
                transaction_row(
                    NOW - timedelta(days=idx + 1),
                    f"ubh{idx}",
                    date="2026-10-10",
                    amount_pt=12000,
                    my_share_pt=12000,
                    kind="free",
                    category="أكل › مطاعم",
                    category_source="owner",
                    note="أوبر للمطار",
                    merchant="Uber",
                    merchant_key="uber",
                    source="form",
                    channel="web",
                    message_id=f"ubh{idx}",
                    account="cash",
                )
            ]
        )
    target = transaction_row(
        NOW,
        "ub_target",
        date="2026-10-15",
        amount_pt=15000,
        my_share_pt=15000,
        kind="free",
        category="أكل › مطاعم",
        category_source="owner",
        note="أوبر للمطار",
        merchant="Uber",
        merchant_key="uber",
        source="form",
        channel="web",
        message_id="ub_target",
        account="cash",
    )
    store.add_transactions([target])
    core.bust_caches()

    status, body = _call(api, "POST", f"/api/entries/{target['RowKey']}/categorize")
    assert status == 200
    assert body["category"] == "مواصلات › أوبر"
    assert len(propose_calls) == 1
    assert propose_calls[0]["examples"] == []
    assert len(fit_calls) == 1

    status_b, body_b = _call(
        api, "POST", "/api/entries/bulk", {"action": "categorize", "ids": [target["RowKey"]]}
    )
    assert status_b == 200 and body_b["count"] == 1
    assert len(propose_calls) == 2
    assert propose_calls[1]["examples"] == []
    assert len(fit_calls) == 2
    saved = store.get("transactions", target["RowKey"])
    assert saved["category"] == "مواصلات › أوبر"
    assert saved["category_source"] == "ai"

    monkeypatch.setenv("AI_MONTHLY_CAP_USD", "0")
    status_c, body_c = _call(api, "POST", f"/api/entries/{target['RowKey']}/categorize")
    assert status_c == 200
    assert body_c["category"] == ""
