"""Tests for Slice 7: v2 receipts, policy total math, PATCH /entries/{id}/receipt, and per-line categorization."""

import json
from datetime import UTC, datetime
from types import SimpleNamespace

from pydantic import ValidationError

from falousi import auth, parser, webapi
from falousi.core import Core, Settings
from falousi.domain import policy
from falousi.storage.store import transaction_row

NOW = datetime(2026, 10, 15, 12, 0, tzinfo=UTC)


def _setup(store, categorize_lines=None, fit_category=None):
    core = Core(
        store,
        lambda *_a, **_k: parser.UNKNOWN,
        Settings(),
        categorize_lines=categorize_lines,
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


def test_policy_line_pt_rounding_and_receipt_total_with_extras_and_missing():
    assert policy.line_pt({"qty": 2, "unit_pt": 4200}) == 8400
    assert policy.line_pt({"qty": 1.5, "unit_pt": 333}) == 500
    assert policy.line_pt({"qty": 0.5, "unit_pt": 105}) == 53
    assert policy.line_pt({"qty": 2, "unit_pt": None}) is None

    receipt = {
        "v": 2,
        "lines": [
            {"id": "l1", "name": "Yogurt", "qty": 2, "unit_pt": 4200, "pt": 8400},
            {"id": "l2", "name": "Mystery item", "qty": 1, "unit_pt": None, "pt": None},
            {"id": "l3", "name": "Bread", "qty": 1, "unit_pt": 1500, "pt": 1500},
        ],
        "vat_pt": 1400,
        "service_pt": 500,
        "delivery_pt": 2000,
        "discount_pt": 300,
    }
    assert policy.receipt_total(receipt) == 8400 + 1500 + 1400 + 500 + 2000 - 300
    missing = policy.missing_prices(receipt)
    assert len(missing) == 1
    assert missing[0]["id"] == "l2"


def test_policy_receipt_v2_upgrades_v1_cleanly():
    v1 = {
        "merchant": "Delta Supermarket",
        "store_type": "Grocery",
        "time": "21:11",
        "payment": "Cash",
        "lines": [
            {"name": "Greek yogurt 180g", "item": "زبادي يوناني", "pt": 8400, "qty": 2},
            {"name": "Milk", "pt": 4000},
        ],
        "vat_pt": 500,
        "service_pt": 0,
        "total_pt": 13000,
    }
    v2 = policy.receipt_v2(v1)
    assert v2["v"] == 2
    assert v2["merchant"] == "Delta Supermarket"
    assert v2["total_pt"] == 8400 + 4000 + 500
    assert v2["stated_total_pt"] == 13000
    assert v2["lines"][0]["id"] == "l1"
    assert v2["lines"][0]["unit_pt"] == 4200
    assert v2["lines"][0]["pt"] == 8400
    assert v2["lines"][0]["price_source"] == "printed"
    assert v2["lines"][1]["id"] == "l2"
    assert v2["lines"][1]["qty"] == 1
    assert v2["lines"][1]["unit_pt"] == 4000
    assert policy.receipt_v2(v2)["total_pt"] == v2["total_pt"]


def test_patch_receipt_recomputes_amount_validates_and_audits(store):
    core, api = _setup(store)
    core.category("بقالة")
    row = transaction_row(
        NOW,
        "rc1",
        date="2026-10-15",
        amount_pt=10000,
        my_share_pt=10000,
        kind="free",
        note="Delta",
        source="screenshot",
        channel="telegram",
        message_id="rc1",
        account="cash",
        receipt=json.dumps(
            {"merchant": "Delta", "lines": [{"name": "Juice", "pt": 10000}], "total_pt": 10000}
        ),
    )
    store.add_transactions([row])

    # Validation failures: negative qty, negative unit_pt, > 100 lines
    bad_qty = {
        "merchant": "Delta",
        "lines": [{"id": "l1", "name": "Juice", "qty": -1, "unit_pt": 5000}],
    }
    assert _call(api, "PATCH", f"/api/entries/{row['RowKey']}/receipt", bad_qty)[0] == 400
    bad_zero_qty = {
        "merchant": "Delta",
        "lines": [{"id": "l1", "name": "Juice", "qty": 0, "unit_pt": 5000}],
    }
    assert _call(api, "PATCH", f"/api/entries/{row['RowKey']}/receipt", bad_zero_qty)[0] == 400
    bad_money = {
        "merchant": "Delta",
        "lines": [{"id": "l1", "name": "Juice", "qty": 1, "unit_pt": -50}],
    }
    assert _call(api, "PATCH", f"/api/entries/{row['RowKey']}/receipt", bad_money)[0] == 400
    too_many = {
        "merchant": "Delta",
        "lines": [{"id": f"l{i}", "name": "x", "qty": 1, "unit_pt": 100} for i in range(101)],
    }
    assert _call(api, "PATCH", f"/api/entries/{row['RowKey']}/receipt", too_many)[0] == 400

    # Patch with tampered total_pt/pt & stated_total_pt mismatch: code recomputes total_pt and entry amount_pt
    payload = {
        "merchant": "Delta Supermarket",
        "store_type": "Grocery",
        "time": "20:15",
        "payment": "Visa",
        "lines": [
            {
                "id": "l1",
                "name": "Orange Juice",
                "original": "عصير برتقال",
                "qty": 2,
                "unit_pt": 3500,
                "pt": 999999,  # ignored, code recomputes 7000
                "category": "بقالة",
            },
            {
                "id": "l2",
                "name": "Chips",
                "qty": 1,
                "unit_pt": None,
                "category": "",
            },
        ],
        "vat_pt": 1000,
        "service_pt": 0,
        "delivery_pt": 500,
        "discount_pt": 200,
        "total_pt": 1,  # ignored, code recomputes 7000 + 1000 + 500 - 200 = 8300
        "stated_total_pt": 9000,
    }
    status, body = _call(api, "PATCH", f"/api/entries/{row['RowKey']}/receipt", payload)
    assert status == 200
    assert body["mismatch_pt"] == 8300 - 9000
    assert body["entry"]["amount_pt"] == 8300
    assert body["entry"]["receipt"]["total_pt"] == 8300
    assert body["entry"]["receipt"]["lines"][0]["pt"] == 7000
    assert body["entry"]["receipt"]["lines"][0]["category_source"] == "owner"
    assert body["entry"]["receipt"]["lines"][1]["pt"] is None
    assert body["entry"]["receipt"]["lines"][1]["price_source"] == "none"
    saved = store.get("transactions", row["RowKey"])
    assert saved["amount_pt"] == 8300
    assert saved["my_share_pt"] == 8300
    assert saved["time"] == "20:15"

    # Undo restores original receipt and amount_pt
    run_id = body["undo"]["run_id"]
    status, undone = _call(api, "POST", f"/api/runs/{run_id}/undo")
    assert status == 200
    assert undone["undone"] == 1
    restored = store.get("transactions", row["RowKey"])
    assert restored["amount_pt"] == 10000


def test_enrich_prefills_per_line_categories_once_without_touching_owner_or_totals(store):
    calls = []

    def cat_lines(**kwargs):
        calls.append(kwargs)
        return {"l1": "› / >", "l2": "بقالة", "l3": "أكل بره"}

    core, _ = _setup(store, categorize_lines=cat_lines)
    core.category("بقالة")
    core.category("أكل بره")

    v2 = {
        "v": 2,
        "merchant": "Metro",
        "lines": [
            {
                "id": "l1",
                "name": "Thing",
                "qty": 1,
                "unit_pt": 1000,
                "pt": 1000,
                "category": "",
                "category_source": "",
            },
            {
                "id": "l2",
                "name": "Milk",
                "qty": 1,
                "unit_pt": 2000,
                "pt": 2000,
                "category": "",
                "category_source": "",
            },
            {
                "id": "l3",
                "name": "Owner Choice",
                "qty": 1,
                "unit_pt": 3000,
                "pt": 3000,
                "category": "بقالة",
                "category_source": "owner",
            },
        ],
        "total_pt": 6000,
    }
    row = transaction_row(
        NOW,
        "rc2",
        date="2026-10-15",
        amount_pt=6000,
        my_share_pt=6000,
        kind="free",
        category="بقالة",
        category_source="owner",
        note="Metro",
        source="screenshot",
        channel="telegram",
        message_id="rc2",
        account="cash",
        receipt=json.dumps(v2),
    )
    store.add_transactions([row])

    core.enrich_entry(row["RowKey"], NOW)
    assert len(calls) == 1
    assert "categories" not in calls[0]
    sent_ids = [line["id"] for line in calls[0]["lines"]]
    assert sent_ids == ["l1", "l2"]  # owner line l3 excluded

    saved = store.get("transactions", row["RowKey"])
    assert saved["amount_pt"] == 6000
    saved_rc = json.loads(saved["receipt"])
    by_id = {line["id"]: line for line in saved_rc["lines"]}
    assert by_id["l1"]["category"] == ""
    assert by_id["l2"]["category"] == "بقالة"
    assert by_id["l2"]["category_source"] == "ai"
    assert by_id["l3"]["category"] == "بقالة"
    assert by_id["l3"]["category_source"] == "owner"


def test_enrich_receipt_lines_two_step_blind_propose_deduped_fit_and_empty_tree(store):
    proposed, fitted = [], []

    def cat_lines(**kwargs):
        proposed.append(kwargs)
        return {"l1": "بقالة › ألبان", "l2": "بقالة › ألبان", "l3": "منظفات"}

    def fit(**kwargs):
        fitted.append(kwargs)
        return kwargs["label"]

    core, _ = _setup(store, categorize_lines=cat_lines, fit_category=fit)
    v2 = {
        "v": 2,
        "merchant": "Metro",
        "lines": [
            {
                "id": "l1",
                "name": "Milk",
                "qty": 1,
                "unit_pt": 2000,
                "pt": 2000,
                "category": "",
                "category_source": "",
            },
            {
                "id": "l2",
                "name": "Yogurt",
                "qty": 1,
                "unit_pt": 1500,
                "pt": 1500,
                "category": "",
                "category_source": "",
            },
            {
                "id": "l3",
                "name": "Dish soap",
                "qty": 1,
                "unit_pt": 2500,
                "pt": 2500,
                "category": "",
                "category_source": "",
            },
        ],
        "total_pt": 6000,
    }
    row = transaction_row(
        NOW,
        "rc_two",
        date="2026-10-15",
        amount_pt=6000,
        my_share_pt=6000,
        kind="free",
        category="بقالة",
        category_source="owner",
        note="Metro",
        source="screenshot",
        channel="telegram",
        message_id="rc_two",
        account="cash",
        receipt=json.dumps(v2),
    )
    store.add_transactions([row])

    res = core.enrich_entry(row["RowKey"], NOW)
    assert res["updated"] is True
    assert len(proposed) == 1
    assert "categories" not in proposed[0]
    assert len(fitted) == 2
    assert fitted[0]["label"] == "بقالة › ألبان"
    assert fitted[0]["tree"] == []
    assert fitted[1]["label"] == "منظفات"
    assert ("بقالة › ألبان", 0) in fitted[1]["tree"]

    saved_rc = json.loads(store.get("transactions", row["RowKey"])["receipt"])
    by_id = {line["id"]: line for line in saved_rc["lines"]}
    assert by_id["l1"]["category"] == "بقالة › ألبان"
    assert by_id["l2"]["category"] == "بقالة › ألبان"
    assert by_id["l3"]["category"] == "منظفات"
    assert all(by_id[k]["category_source"] == "ai" for k in ("l1", "l2", "l3"))
    assert "بقالة › ألبان" in core.all_categories()
    assert "منظفات" in core.all_categories()

    res2 = core.enrich_entry(row["RowKey"], NOW)
    assert res2["updated"] is False
    assert len(proposed) == 1
    assert len(fitted) == 2


def test_enrich_receipt_lines_fit_reuses_stored_spelling_and_rejects_bad_output(store):
    fitted = []

    def cat_lines(**_kwargs):
        return {"l1": "سوبرماركت", "l2": "شيء"}

    def fit(**kwargs):
        fitted.append(kwargs)
        return "  بقالة  " if kwargs["label"] == "سوبرماركت" else "› / >"

    core, _ = _setup(store, categorize_lines=cat_lines, fit_category=fit)
    core.category("بقالة")
    for idx in range(2):
        store.add_transactions(
            [
                transaction_row(
                    NOW,
                    f"g{idx}",
                    date="2026-10-10",
                    amount_pt=3000,
                    my_share_pt=3000,
                    kind="free",
                    category="بقالة",
                    category_source="owner",
                    note=f"item{idx}",
                    source="form",
                    channel="web",
                    message_id=f"g{idx}",
                    account="cash",
                )
            ]
        )

    v2 = {
        "v": 2,
        "merchant": "Metro",
        "lines": [
            {
                "id": "l1",
                "name": "Groceries",
                "qty": 1,
                "unit_pt": 2000,
                "pt": 2000,
                "category": "",
                "category_source": "",
            },
            {
                "id": "l2",
                "name": "Unknown",
                "qty": 1,
                "unit_pt": 1000,
                "pt": 1000,
                "category": "",
                "category_source": "",
            },
        ],
        "total_pt": 3000,
    }
    row = transaction_row(
        NOW,
        "rc_fit",
        date="2026-10-15",
        amount_pt=3000,
        my_share_pt=3000,
        kind="free",
        category="بقالة",
        category_source="owner",
        note="Metro",
        source="screenshot",
        channel="telegram",
        message_id="rc_fit",
        account="cash",
        receipt=json.dumps(v2),
    )
    store.add_transactions([row])

    core.enrich_entry(row["RowKey"], NOW)
    assert ("بقالة", 3) in fitted[0]["tree"]
    saved_rc = json.loads(store.get("transactions", row["RowKey"])["receipt"])
    by_id = {line["id"]: line for line in saved_rc["lines"]}
    assert by_id["l1"]["category"] == "بقالة"
    assert by_id["l1"]["category_source"] == "ai"
    assert by_id["l2"]["category"] == ""


def test_parser_categorize_receipt_lines_valid_and_invalid():
    class FakeClient:
        def __init__(self, outcome):
            self.outcome = outcome
            self.seen_messages = []
            self.chat = SimpleNamespace(completions=SimpleNamespace(parse=self._parse))

        def _parse(self, **kwargs):
            self.seen_messages.append(kwargs.get("messages") or [])
            if isinstance(self.outcome, Exception):
                raise self.outcome
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(parsed=self.outcome))],
                usage=SimpleNamespace(prompt_tokens=1, completion_tokens=1, total_tokens=2),
            )

    parsed_ok = parser.ReceiptLinesCategories(
        lines=[parser.LineCategory(id="l1", category="بقالة")]
    )
    ok_client = FakeClient(parsed_ok)
    assert parser.categorize_receipt_lines(ok_client, "dep", [{"id": "l1", "name": "milk"}]) == {
        "l1": "بقالة"
    }
    sys_prompt = ok_client.seen_messages[0][0]["content"]
    assert "Categories:" not in sys_prompt
    assert "not shown any existing categories" in sys_prompt
    try:
        parser.ReceiptLinesCategories.model_validate({"lines": "bad"})
    except ValidationError as exc:
        err = exc
    assert (
        parser.categorize_receipt_lines(FakeClient(err), "dep", [{"id": "l1", "name": "milk"}])
        == {}
    )


def test_patch_receipt_keeps_sms_bank_amount_fixed_and_reports_mismatch(store):
    core, api = _setup(store)
    core.category("بقالة")
    row = transaction_row(
        NOW,
        "rc_sms",
        date="2026-10-15",
        amount_pt=50_000,
        my_share_pt=50_000,
        kind="free",
        note="Carrefour Maadi",
        source="sms",
        channel="telegram",
        message_id="sms-1",
        account="bank",
        receipt=json.dumps(
            {"merchant": "Carrefour", "lines": [{"name": "Milk", "pt": 10_000}], "total_pt": 10_000}
        ),
    )
    store.add_transactions([row])

    payload = {
        "merchant": "Carrefour Maadi",
        "source": "manual",
        "lines": [
            {"id": "l1", "name": "Milk", "qty": 2, "unit_pt": 15_000, "category": "بقالة"},
            {"id": "l2", "name": "Bread", "qty": 1, "unit_pt": 8_000, "category": "بقالة"},
        ],
        "vat_pt": 0,
        "service_pt": 0,
        "delivery_pt": 0,
        "discount_pt": 0,
        "stated_total_pt": None,
    }
    status, body = _call(api, "PATCH", f"/api/entries/{row['RowKey']}/receipt", payload)
    assert status == 200
    assert body["entry"]["amount_pt"] == 50_000
    assert body["entry"]["receipt"]["total_pt"] == 38_000
    assert body["mismatch_pt"] == 38_000 - 50_000

    saved = store.get("transactions", row["RowKey"])
    assert saved["amount_pt"] == 50_000
    assert saved["my_share_pt"] == 50_000
    assert json.loads(saved["receipt"])["total_pt"] == 38_000

    # Matching lines clear mismatch_pt while still keeping bank total
    payload["lines"][1]["unit_pt"] = 20_000
    status2, body2 = _call(api, "PATCH", f"/api/entries/{row['RowKey']}/receipt", payload)
    assert status2 == 200
    assert body2["mismatch_pt"] == 0
    assert body2["entry"]["amount_pt"] == 50_000


def test_receipt_editor_shows_bank_charge_mismatch_for_sms():
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    editor = (root / "web" / "src" / "entries" / "ReceiptEditor.jsx").read_text(encoding="utf-8")
    i18n = (root / "web" / "src" / "i18n" / "en.js").read_text(encoding="utf-8")

    assert 'entry?.source === "sms"' in editor or 'source === "sms"' in editor
    assert "bankMismatch" in editor
    assert "Lines add up to" in i18n and "the bank charged" in i18n
