"""Backup format v2, delivery guarantees, and Web/Telegram restore (Slice 15)."""

import dataclasses
import gzip
import hashlib
import json
import re
import uuid
from datetime import UTC, datetime
from types import SimpleNamespace

import httpx
import pytest
from azure.data.tables import EdmType, EntityProperty
from helpers import NOW, add

import function_app
from falousi import auth, webapi
from falousi.core import Core, Settings
from falousi.domain import messages
from falousi.storage import export
from falousi.storage.store import PARTITIONS, TRANSACTION_DEFAULTS, time_key

CHAT_ID = 987654
SECRET = "web-session-secret"
BASE = "https://app.example"
HASH = "test-secret-hash-value"
WEBHOOK_SECRET = "tg-webhook-secret"
BOT_TOKEN = "123456:FAKE-TOKEN-NOT-REAL"


def _seed_all_partitions(store):
    """Put at least one row in every PARTITIONS table, covering Int64, datetime, bytes, GUID, Arabic and receipt JSON."""
    now = datetime(2026, 10, 15, 12, 30, 0, tzinfo=UTC)
    receipt_json = json.dumps(
        {
            "v": 2,
            "merchant": "سوبرماركت دلتا",
            "lines": [{"id": "l1", "name": "زبادي يوناني", "pt": 8400}],
            "total_pt": 8400,
        },
        ensure_ascii=False,
    )
    rows_by_table = {
        "transactions": TRANSACTION_DEFAULTS
        | {
            "RowKey": time_key(1_760_531_400_000, "tx1"),
            "id": "tx1",
            "created_utc": now.isoformat(),
            "date": "2026-10-15",
            "amount_pt": 8400,
            "my_share_pt": 8400,
            "kind": "free",
            "note": "زبادي يوناني من دلتا",
            "raw_text": "سوبرماركت دلتا 84",
            "source": "photo",
            "channel": "telegram",
            "account": "cash",
            "receipt": receipt_json,
            "big_seq": EntityProperty(2**42 + 9, EdmType.INT64),
            "small_i64": EntityProperty(77, EdmType.INT64),
            "seen_at": now,
            "digest": b"\x01\x02\xab",
            "uid": uuid.UUID("11111111-2222-3333-4444-555555555555"),
        },
        "accounts": {
            "RowKey": "cash",
            "name": "فلوس",
            "type": "cash",
            "is_default": True,
            "opening_balance_pt": 150000,
            "archived": False,
        },
        "trades": {
            "RowKey": "tr1",
            "account": "thndr",
            "ticker": "COMI",
            "side": "buy",
            "quantity": 10.0,
            "price_pt": 8500,
            "date": "2026-10-10",
        },
        "valuations": {
            "RowKey": "val1",
            "account": "thndr",
            "ticker": "COMI",
            "value_pt": 90000,
            "as_of": "2026-10-15",
            "source": "form",
        },
        "goals": {
            "RowKey": "g1",
            "name": "سفرية",
            "price_pt": 3000000,
            "priority": 1,
            "status": "active",
        },
        "plans": {
            "RowKey": "2026-10",
            "free_pt": 800000,
            "fixed_pt": 300000,
            "goal_allocations": "{}",
        },
        "paths": {"RowKey": "p1", "name": "خطة", "monthly_saving_pt": 500000},
        "categories": {
            "RowKey": "cat1",
            "canonical": "أكل وشرب › قهوة",
            "name": "قهوة",
            "parent": "أكل وشرب",
        },
        "people": {"RowKey": "carmen", "name": "كارمن"},
        "agentruns": {
            "RowKey": "run1",
            "status": "done",
            "kind": "daily",
            "created_utc": now.isoformat(),
        },
        "audit": {
            "RowKey": "au1",
            "action": "edit",
            "table": "transactions",
            "row": "tx1",
            "at": now.isoformat(),
        },
        "proposals": {"RowKey": "pr1", "type": "budget", "status": "open", "payload": "{}"},
        "agentnotes": {"RowKey": "n1", "text": "بيشرب قهوة الصبح", "created_utc": now.isoformat()},
        "state": {"RowKey": "config", "monthly_budget_pt": 950000, "profile": "مصروف شخصي"},
        "chat": {"RowKey": "ch1", "role": "user", "text": "فاضل كام؟", "at": now.isoformat()},
        "allocations": {
            "RowKey": "al1",
            "date": "2026-10-01",
            "income_pt": 2000000,
            "free_pt": 800000,
            "goals": "{}",
        },
        "lessons": {"RowKey": "le1", "note": "قهوة", "category": "أكل وشرب › قهوة", "hits": 3},
        "merchants": {
            "RowKey": "دلتا",
            "name": "سوبر ماركت دلتا",
            "aliases": '["delta"]',
            "store_type": "سوبرماركت",
            "category": "أكل وشرب › بقالة",
            "count": 3,
            "last_date": "2026-10-15",
        },
        "prices": {
            "RowKey": "لبن|دلتا",
            "item": "لبن",
            "item_key": "لبن",
            "merchant": "سوبر ماركت دلتا",
            "merchant_key": "دلتا",
            "unit_pt": 4500,
            "median_pt": 4500,
            "count": 1,
            "last_date": "2026-10-15",
            "source": "printed",
        },
        "catrules": {
            "RowKey": "cr1",
            "name": "Coffee beans",
            "match_type": "keyword",
            "pattern": "x beans",
            "scope": "subtree",
            "target_category_id": "cat1",
            "priority": 10,
            "enabled": True,
            "hits": 2,
        },
        "memories": {
            "RowKey": "mem_11223344",
            "label": "Coffee note",
            "merchant_id": "mer_11223344",
            "min_amount_pt": 8600,
            "max_amount_pt": 8600,
            "set_note": "Iced latte",
            "set_category_name": "أكل › قهوة",
            "priority": 10,
            "enabled": True,
            "hits": 1,
            "origin": "owner",
        },
    }
    assert set(rows_by_table) == set(PARTITIONS)
    for table, row in rows_by_table.items():
        store.upsert(
            table, row["RowKey"], {k: v for k, v in row.items() if k != "RowKey"}
        ) if hasattr(store, "upsert") else store.tables[table].upsert_entity(
            {"PartitionKey": PARTITIONS[table]} | row, mode="replace"
        )


def test_dump_covers_every_partition_and_is_gzip_v2(store, monkeypatch):
    _seed_all_partitions(store)
    monkeypatch.setenv("APP_VERSION", "deadbeef1234")
    monkeypatch.setenv("ALLOWED_CHAT_ID", "987654")
    monkeypatch.setenv("WEB_BASE_URL", "https://falousi.example")
    monkeypatch.setenv("FOUNDRY_API_KEY", "sk-never-export")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", BOT_TOKEN)
    monkeypatch.setenv("WEB_SESSION_SECRET", SECRET)
    monkeypatch.setenv("WEB_PASSWORD_HASH", HASH)

    raw = export.dump(store)
    assert raw[:2] == b"\x1f\x8b"
    payload = json.loads(gzip.decompress(raw))
    assert payload["format"] == "falousi-backup"
    assert payload["version"] == 2
    assert payload["app_version"] == "deadbeef1234"
    assert set(payload["tables"]) == set(PARTITIONS)
    assert payload["counts"] == {name: len(payload["tables"][name]) for name in PARTITIONS}
    canonical = json.dumps(
        payload["tables"], sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    assert payload["sha256"] == hashlib.sha256(canonical).hexdigest()
    assert payload["settings"]["ALLOWED_CHAT_ID"] == "987654"
    assert payload["settings"]["WEB_BASE_URL"] == "https://falousi.example"
    for leaked in (
        "FOUNDRY_API_KEY",
        "TELEGRAM_BOT_TOKEN",
        "WEB_SESSION_SECRET",
        "WEB_PASSWORD_HASH",
    ):
        assert leaked not in payload["settings"]


def test_no_secret_looking_key_can_appear_even_if_allowlisted(monkeypatch):
    names = [
        "ALLOWED_CHAT_ID",
        "FOUNDRY_API_KEY",
        "WEB_SESSION_SECRET",
        "TELEGRAM_BOT_TOKEN",
        "WEB_PASSWORD_HASH",
        "SOME_CUSTOM_KEY",
        "OAUTH_SECRET",
        "ACCESS_TOKEN_V2",
        "DB_PASSWORD",
        "SALTED_HASH",
    ]
    for name in names:
        monkeypatch.setenv(name, f"val-{name}")
    got = export.exported_settings(allowlist=tuple(names))
    assert list(got.keys()) == ["ALLOWED_CHAT_ID"]


def test_round_trip_all_tables_edm_types_arabic_and_receipt_on_azurite(store):
    _seed_all_partitions(store)
    first_gz = export.dump(store)
    first = json.loads(gzip.decompress(first_gz))

    store.wipe()
    assert export.is_empty(store)

    export.restore(store, first_gz)
    second_gz = export.dump(store)
    second = json.loads(gzip.decompress(second_gz))

    assert second["tables"] == first["tables"]
    tx = store.rows("transactions")[0]
    assert isinstance(tx["big_seq"], EntityProperty)
    assert tx["big_seq"].value == 2**42 + 9
    assert isinstance(tx["small_i64"], EntityProperty)
    assert tx["small_i64"].value == 77
    assert isinstance(tx["seen_at"], datetime)
    assert tx["digest"] == b"\x01\x02\xab"
    assert tx["uid"] == uuid.UUID("11111111-2222-3333-4444-555555555555")
    assert "سوبرماركت دلتا" in tx["receipt"]


def test_tampered_or_truncated_backup_rejected_before_any_write(store):
    _seed_all_partitions(store)
    good_gz = export.dump(store)
    good = json.loads(gzip.decompress(good_gz))
    store.wipe()

    bad_sha = json.loads(json.dumps(good))
    bad_sha["tables"]["accounts"][0]["name"] = "معدّل"

    bad_counts = json.loads(json.dumps(good))
    bad_counts["counts"]["transactions"] = 99

    bad_format = dict(good, format="other-app")
    bad_version = dict(good, version=99)
    unknown_table = json.loads(json.dumps(good))
    unknown_table["tables"]["evil"] = []
    unknown_table["counts"]["evil"] = 0
    bad_edm = json.loads(json.dumps(good))
    bad_edm["tables"]["state"][0]["bad"] = {"_t": "Int64", "v": "not-an-int"}
    bad_edm["sha256"] = hashlib.sha256(
        json.dumps(
            bad_edm["tables"], sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode("utf-8")
    ).hexdigest()

    samples = [
        b"",
        good_gz[: len(good_gz) // 2],
        gzip.compress(b"{not-json"),
        b"not-gzip-not-json",
        gzip.compress(json.dumps(bad_sha).encode()),
        gzip.compress(json.dumps(bad_counts).encode()),
        gzip.compress(json.dumps(bad_format).encode()),
        gzip.compress(json.dumps(bad_version).encode()),
        gzip.compress(json.dumps(unknown_table).encode()),
        gzip.compress(json.dumps(bad_edm).encode()),
    ]
    for sample in samples:
        with pytest.raises(export.BackupError):
            export.restore(store, sample)
        assert export.is_empty(store)


def test_restore_refuses_non_empty_storage(store):
    _seed_all_partitions(store)
    backup = export.dump(store)
    store.wipe()
    store.put("state", "marker", {"flag": True})
    with pytest.raises(export.BackupError):
        export.restore(store, backup)
    assert store.get("state", "marker")["flag"] is True
    assert store.rows("transactions") == []


def test_restore_supports_v1_plain_json_and_100_row_batching(store):
    tx_rows = [
        TRANSACTION_DEFAULTS
        | {
            "PartitionKey": PARTITIONS["transactions"],
            "RowKey": time_key(1_760_500_000_000 + i * 1000, f"r{i:03d}"),
            "id": f"r{i:03d}",
            "created_utc": NOW.isoformat(),
            "date": "2026-10-15",
            "amount_pt": 1000 + i,
            "my_share_pt": 1000 + i,
            "kind": "free",
            "note": f"قهوة {i}",
        }
        for i in range(125)
    ]
    v1_bytes = json.dumps(
        {"transactions": tx_rows, "state": [{"RowKey": "config", "monthly_budget_pt": 800000}]},
        ensure_ascii=False,
    ).encode("utf-8")
    export.restore(store, v1_bytes)
    assert len(store.rows("transactions")) == 125

    v2_bytes = export.dump(store)
    export.restore(store, v2_bytes, force=True)
    export.restore(store, v2_bytes, force=True)
    assert len(store.rows("transactions")) == 125


class FakeTelegramWorld:
    def __init__(self, store, traces, monkeypatch):
        self.store = store
        self.sent = []
        self.documents = []
        self.files = {}
        self.edited_markups = []
        self.downloads = 0
        self.fail_send_document = False
        self.queued = []
        self.work = SimpleNamespace(set=self.queued.append)

        def answer(request):
            path = request.url.path.rsplit("/", 1)[-1]
            if request.url.path.startswith("/file/"):
                self.downloads += 1
                data = self.files.get(path)
                if data is None:
                    return httpx.Response(404)
                return httpx.Response(
                    200, content=data, headers={"content-type": "application/octet-stream"}
                )
            if path == "sendMessage":
                body = json.loads(request.content)
                self.sent.append(body)
                return httpx.Response(200, json={"result": {"message_id": 100 + len(self.sent)}})
            if path == "sendDocument":
                if self.fail_send_document:
                    return httpx.Response(500)
                raw = request.read()
                match = re.search(rb'filename="([^"]+)"', raw)
                fname = match.group(1).decode() if match else ""
                header_end = raw.find(b"\r\n\r\n", match.end() if match else 0)
                body_start = header_end + 4
                body_end = raw.find(b"\r\n--", body_start)
                self.documents.append((fname, raw[body_start:body_end]))
                return httpx.Response(
                    200, json={"result": {"message_id": 200 + len(self.documents)}}
                )
            if path == "getFile":
                file_id = json.loads(request.content)["file_id"]
                return httpx.Response(200, json={"result": {"file_path": file_id}})
            if path == "answerCallbackQuery":
                return httpx.Response(200, json={"result": True})
            if path == "editMessageReplyMarkup":
                self.edited_markups.append(json.loads(request.content))
                return httpx.Response(200, json={"result": True})
            return httpx.Response(200, json={"result": {}})

        self.http = httpx.Client(transport=httpx.MockTransport(answer))
        monkeypatch.setenv("TELEGRAM_BOT_TOKEN", BOT_TOKEN)
        monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", WEBHOOK_SECRET)
        monkeypatch.setenv("ALLOWED_CHAT_ID", str(CHAT_ID))
        monkeypatch.setenv("FOUNDRY_BASE_URL", "https://foundry.example")
        monkeypatch.setenv("FOUNDRY_API_KEY", "foundry-secret")
        monkeypatch.setenv("PARSE_DEPLOYMENT", "parse")
        monkeypatch.setenv("WEB_SESSION_SECRET", SECRET)
        monkeypatch.setenv("WEB_PASSWORD_HASH", HASH)
        function_app.deps.cache_clear()
        deps = dataclasses.replace(function_app.build(self.http), traces=traces)
        monkeypatch.setattr(function_app, "deps", lambda: deps)


def test_weekly_backup_sends_gz_and_notifies_owner_on_failure(store, traces, monkeypatch):
    w = FakeTelegramWorld(store, traces, monkeypatch)
    _seed_all_partitions(store)

    function_app.weekly_backup.build().get_user_function()(None)
    assert len(w.documents) == 1
    fname, doc_bytes = w.documents[0]
    assert fname.endswith(".json.gz")
    assert doc_bytes[:2] == b"\x1f\x8b"
    assert len(json.loads(gzip.decompress(doc_bytes))["tables"]["transactions"]) == 1

    # Failure notifies owner with error class only (never values/secrets)
    w.sent.clear()
    w.fail_send_document = True
    function_app.weekly_backup.build().get_user_function()(None)
    assert len(w.sent) == 1
    assert "فشلت (HTTPStatusError)" in w.sent[0]["text"]
    assert "/backup" in w.sent[0]["text"]
    assert BOT_TOKEN not in w.sent[0]["text"]

    # Over 45 MB sends a warning text instead of attempting an oversized upload
    w.sent.clear()
    w.fail_send_document = False
    monkeypatch.setattr(export, "dump", lambda *_a, **_k: b"\x1f\x8b" + b"0" * (46 * 1024 * 1024))
    function_app.weekly_backup.build().get_user_function()(None)
    assert len(w.documents) == 1  # no second document uploaded
    assert len(w.sent) == 1
    assert "45" in w.sent[0]["text"] or "٤٥" in w.sent[0]["text"]


def test_telegram_backup_command_and_restore_flow(store, traces, monkeypatch):
    w = FakeTelegramWorld(store, traces, monkeypatch)
    _seed_all_partitions(store)
    backup_bytes = export.dump(store)

    # /backup sends .json.gz document
    req = function_app.func.HttpRequest(
        method="POST",
        url="https://x/api/telegram",
        headers={"X-Telegram-Bot-Api-Secret-Token": WEBHOOK_SECRET},
        body=json.dumps(
            {
                "update_id": 1,
                "message": {"message_id": 1, "chat": {"id": CHAT_ID}, "text": "/backup"},
            }
        ).encode(),
    )
    function_app.telegram_webhook.build().get_user_function()(req, w.work)
    assert len(w.documents) == 1
    assert w.documents[0][0].endswith(".json.gz")

    # Document sent when storage is NOT empty refuses restore
    w.files["f1"] = backup_bytes
    w.sent.clear()
    req_nonempty = function_app.func.HttpRequest(
        method="POST",
        url="https://x/api/telegram",
        headers={"X-Telegram-Bot-Api-Secret-Token": WEBHOOK_SECRET},
        body=json.dumps(
            {
                "update_id": 2,
                "message": {
                    "message_id": 2,
                    "chat": {"id": CHAT_ID},
                    "document": {"file_id": "f1", "file_name": "falousi-backup-2026-10-15.json.gz"},
                },
            }
        ).encode(),
    )
    function_app.telegram_webhook.build().get_user_function()(req_nonempty, w.work)
    assert any("فاضي" in m["text"] for m in w.sent)

    # Wipe -> empty storage. Wrong chat id must be ignored completely (no download, no reply).
    store.wipe()
    assert export.is_empty(store)
    downloads_before = w.downloads
    w.sent.clear()
    req_outsider = function_app.func.HttpRequest(
        method="POST",
        url="https://x/api/telegram",
        headers={"X-Telegram-Bot-Api-Secret-Token": WEBHOOK_SECRET},
        body=json.dumps(
            {
                "update_id": 3,
                "message": {
                    "message_id": 3,
                    "chat": {"id": CHAT_ID + 1},
                    "document": {"file_id": "f1", "file_name": "falousi-backup-2026-10-15.json.gz"},
                },
            }
        ).encode(),
    )
    function_app.telegram_webhook.build().get_user_function()(req_outsider, w.work)
    assert w.downloads == downloads_before
    assert w.sent == []

    # Non-backup document does not enter backup restore
    req_other = function_app.func.HttpRequest(
        method="POST",
        url="https://x/api/telegram",
        headers={"X-Telegram-Bot-Api-Secret-Token": WEBHOOK_SECRET},
        body=json.dumps(
            {
                "update_id": 4,
                "message": {
                    "message_id": 4,
                    "chat": {"id": CHAT_ID},
                    "document": {"file_id": "f1", "file_name": "statement.pdf"},
                },
            }
        ).encode(),
    )
    function_app.telegram_webhook.build().get_user_function()(req_other, w.work)
    assert len(store.rows("transactions")) == 0
    assert w.sent[-1]["text"] == messages.HELP

    # Owner sends valid backup document on empty app -> prompts with confirm button, does NOT restore yet
    w.sent.clear()
    req_valid = function_app.func.HttpRequest(
        method="POST",
        url="https://x/api/telegram",
        headers={"X-Telegram-Bot-Api-Secret-Token": WEBHOOK_SECRET},
        body=json.dumps(
            {
                "update_id": 5,
                "message": {
                    "message_id": 5,
                    "chat": {"id": CHAT_ID},
                    "document": {"file_id": "f1", "file_name": "falousi-backup-2026-10-15.json.gz"},
                },
            }
        ).encode(),
    )
    function_app.telegram_webhook.build().get_user_function()(req_valid, w.work)
    assert len(store.rows("transactions")) == 0
    prompt = w.sent[-1]
    assert "أرجّع النسخة دي؟" in prompt["text"]
    cb_data = prompt["reply_markup"]["inline_keyboard"][0][0]["callback_data"]
    assert cb_data.startswith("restore:")

    # Outsider pressing the confirm button does nothing
    req_cb_outsider = function_app.func.HttpRequest(
        method="POST",
        url="https://x/api/telegram",
        headers={"X-Telegram-Bot-Api-Secret-Token": WEBHOOK_SECRET},
        body=json.dumps(
            {
                "update_id": 6,
                "callback_query": {
                    "id": "cb1",
                    "data": cb_data,
                    "message": {"message_id": 101, "chat": {"id": CHAT_ID + 1}},
                },
            }
        ).encode(),
    )
    function_app.telegram_webhook.build().get_user_function()(req_cb_outsider, w.work)
    assert len(store.rows("transactions")) == 0

    # Owner tapping Confirm restores every table
    req_cb = function_app.func.HttpRequest(
        method="POST",
        url="https://x/api/telegram",
        headers={"X-Telegram-Bot-Api-Secret-Token": WEBHOOK_SECRET},
        body=json.dumps(
            {
                "update_id": 7,
                "callback_query": {
                    "id": "cb2",
                    "data": cb_data,
                    "message": {"message_id": 101, "chat": {"id": CHAT_ID}},
                },
            }
        ).encode(),
    )
    function_app.telegram_webhook.build().get_user_function()(req_cb, w.work)
    store.bust_cache()  # fixture `store` is separate from `function_app.deps().store`
    assert len(store.rows("transactions")) == 1
    assert len(store.rows("accounts")) == 1
    assert w.edited_markups


def test_web_home_empty_backup_send_and_restore_api(store, monkeypatch):
    sent_docs = []
    sent_texts = []
    monkeypatch.setenv("ALLOWED_CHAT_ID", "111")
    monkeypatch.setenv("FOUNDRY_BASE_URL", "https://old.example")
    monkeypatch.setenv("PARSE_DEPLOYMENT", "old-parse")

    core = Core(
        store,
        lambda text, **_: add(50),
        Settings(),
        seed=False,
        send_document=lambda fname, data: sent_docs.append((fname, data)),
        send_text=sent_texts.append,
    )
    api = webapi.WebApi(core, SECRET, BASE, None)
    cookie = auth.session_cookie(SECRET, NOW).split(";")[0]

    def call(method, path, raw=b"{}", headers=None):
        h = {"origin": BASE, "cookie": cookie} | (headers or {})
        return api.handle(method, path, {}, h, raw, NOW)

    # Fresh unseeded store reports empty: True without dirtying storage
    home = json.loads(call("GET", "/api/home").body)
    assert home["empty"] is True
    assert export.is_empty(store)

    # Seed backup from a populated snapshot created with different allowlisted settings
    _seed_all_partitions(store)
    backup_gz = export.dump(store)
    store.wipe()

    # Different settings in current running app
    monkeypatch.setenv("FOUNDRY_BASE_URL", "https://new.example")
    monkeypatch.setenv("PARSE_DEPLOYMENT", "new-parse")

    # Auth & origin checks on POST /api/restore and POST /api/backup/send
    assert api.handle("POST", "/api/restore", {}, {"origin": BASE}, backup_gz, NOW).status == 401
    assert (
        call("POST", "/api/restore", backup_gz, headers={"origin": "https://evil.example"}).status
        == 403
    )
    assert api.handle("POST", "/api/backup/send", {}, {"origin": BASE}, b"{}", NOW).status == 401
    assert (
        call("POST", "/api/backup/send", b"{}", headers={"origin": "https://evil.example"}).status
        == 403
    )

    # Corrupted upload -> 400 and leaves storage empty
    assert call("POST", "/api/restore", b"corrupted").status == 400
    assert export.is_empty(store)

    # Prime _learned cache, restore via web, verify counts, diff_settings, and cache bust
    core.examples("قهوة")
    assert core._learned is not None
    res = call("POST", "/api/restore", backup_gz)
    assert res.status == 200
    body = json.loads(res.body)
    assert body["ok"] is True
    assert body["counts"]["transactions"] == 1
    assert body["counts"]["accounts"] == 1
    diffs = {item["key"]: item for item in body["diff_settings"]}
    assert "FOUNDRY_BASE_URL" in diffs
    assert diffs["FOUNDRY_BASE_URL"]["backup"] == "https://old.example"
    assert diffs["FOUNDRY_BASE_URL"]["current"] == "https://new.example"
    assert core._learned is None

    # After restore, GET /api/home reports empty: False, and second POST /api/restore refuses
    assert json.loads(call("GET", "/api/home").body)["empty"] is False
    assert call("POST", "/api/restore", backup_gz).status == 400

    # GET /api/backup returns .json.gz, and POST /api/backup/send delivers .json.gz via send_document
    dl = call("GET", "/api/backup")
    assert dl.status == 200
    assert 'filename="falousi-backup-2026-10-15.json.gz"' in dl.headers["Content-Disposition"]
    assert dl.body[:2] == b"\x1f\x8b"

    sent = call("POST", "/api/backup/send")
    assert sent.status == 200
    assert len(sent_docs) == 1
    assert sent_docs[0][0].endswith(".json.gz")


def test_parse_backup_rejects_oversized_unpacked_gzip(monkeypatch):
    monkeypatch.setattr(export, "MAX_UNPACKED_BACKUP_BYTES", 256)
    with pytest.raises(export.BackupError, match="maximum unpacked size"):
        export.parse_backup(gzip.compress(b"x" * 1024))
