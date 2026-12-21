"""Slice 6: iOS Shortcut inbound SMS endpoint, bidirectional matching, reimbursements, cash footnote, and notify setting."""

import json
import os
from datetime import timedelta

from helpers import NOW, Bot, add, item, result
from test_web import BASE, SECRET

from falousi import auth, parser, telegram, trace, webapi
from falousi.capture.readers import SmsResult
from falousi.domain import policy


class _FakeSink:
    def __init__(self):
        self.saved = []

    def save(self, tr):
        self.saved.append(tr)
        return 1.0


def _sms_res(**kwargs):
    defaults = {
        "kind": "money",
        "direction": "spend",
        "refund": False,
        "amount": 100.0,
        "merchant": None,
        "account": None,
        "to_account": None,
        "category": None,
        "day": 15,
        "month": 10,
        "year": 2026,
        "balance": None,
        "confidence": "high",
        "currency": "EGP",
        "payee": None,
        "time": "12:00",
        "reference": None,
        "card_last4": "1234",
        "kind_hint": "purchase",
    }
    return SmsResult(**(defaults | kwargs))


def _sms_client(
    store, *, read_sms=None, notify=None, secret="sms-hook-secret-123", match_sms_candidate=None
):
    bot = Bot(store)
    bot.core._match_sms_candidate = match_sms_candidate
    api = webapi.WebApi(
        bot.core,
        SECRET,
        BASE,
        lambda audio, content_type: "",
        notify=notify,
        read_sms=read_sms,
        inbound_sms_secret=secret,
    )
    cookie = auth.session_cookie(SECRET, NOW).split(";")[0]
    return bot, api, cookie


def test_inbound_sms_secret_prefilter_drop_trace_and_secret_scrub(store, monkeypatch):
    assert "INBOUND_SMS_SECRET" in trace.SECRET_SETTINGS
    monkeypatch.setenv("INBOUND_SMS_SECRET", "super-secret-sms-xyz")
    assert (
        "INBOUND_SMS_SECRET" not in os.environ
        or "super-secret-sms-xyz" in trace.Trace("sms", "inbound", "").secrets
    )

    calls = []
    sink = _FakeSink()

    def fake_reader(text):
        calls.append(text)
        return _sms_res(kind="not_money", direction=None, amount=None, kind_hint=None)

    bot, api, _ = _sms_client(store, read_sms=fake_reader, secret="super-secret-sms-xyz")

    # Wrong/missing secret: empty 200 and traced as outsider.
    with trace.request(sink, "sms", "bad_secret"):
        bad = api.handle(
            "POST",
            "/api/inbound/sms",
            {},
            {"x-sms-secret": "wrong"},
            json.dumps({"text": "Debited 50 EGP"}).encode(),
            NOW,
        )
    assert bad.status == 200 and bad.body == b""
    assert len(sink.saved) == 1 and sink.saved[0].outsider == "bad_secret"
    assert sink.saved[0].scrub("Authorization: super-secret-sms-xyz") == "Authorization: [secret]"
    assert calls == []

    # $0 pre-filter drops OTP/personal non-money SMS with 0 AI calls and drops trace completely.
    sink.saved.clear()
    assert policy.looks_like_money_sms("Your verification code OTP is 482910") is False
    assert policy.looks_like_money_sms("Hey are we meeting at 8?") is False
    assert policy.looks_like_money_sms("Your card ***1234 debited by 86.00 EGP at DealApp") is True

    with trace.request(sink, "sms", "prefilter_otp"):
        otp_res = api.handle(
            "POST",
            "/api/inbound/sms",
            {},
            {"x-sms-secret": "super-secret-sms-xyz"},
            json.dumps({"text": "Your OTP for EGP 500 at Shop is 482913"}).encode(),
            NOW,
        )
    assert otp_res.status == 200
    assert json.loads(otp_res.body)["status"] == "ignored"
    assert calls == []
    assert sink.saved == []
    assert bot.saved() == []

    # When AI classifies a passed message as not_money, trace is ALSO dropped and nothing is saved.
    with trace.request(sink, "sms", "ai_non_money"):
        nm_res = api.handle(
            "POST",
            "/api/inbound/sms",
            {},
            {"x-sms-secret": "super-secret-sms-xyz"},
            json.dumps({"text": "Special offer spend 500 EGP at Store"}).encode(),
            NOW,
        )
    assert nm_res.status == 200
    assert json.loads(nm_res.body)["status"] == "ignored"
    assert len(calls) == 1
    assert sink.saved == []
    assert bot.saved() == []


def test_inbound_sms_bank_snapshot_cash_footnote_atm_dedupe_and_currency(store):
    store.merge(
        "accounts",
        "cash",
        {
            "name": "فلوس",
            "type": "cash",
            "opening_balance_pt": 25000_00,
            "is_default": True,
            "archived": False,
        },
    )
    notes = []

    responses = {}

    def fake_reader(text):
        return responses[text]

    bot, api, cookie = _sms_client(
        store, read_sms=fake_reader, notify=lambda msg, **kw: notes.append((msg, kw))
    )
    sms1 = "Thank you for using Sample Bank card ***1234 now Debited by 86.00 EGP at DealApp on 15/10/2026, available now EGP 24000.00 Ref 111222"
    responses[sms1] = _sms_res(
        amount=86.0,
        merchant="DealApp",
        balance=24000.0,
        reference="111222",
        time="11:30",
        kind_hint="purchase",
    )
    r1 = api.handle(
        "POST",
        "/api/inbound/sms",
        {},
        {"x-sms-secret": "sms-hook-secret-123"},
        json.dumps({"text": sms1}).encode(),
        NOW,
    )
    assert r1.status == 200
    assert json.loads(r1.body)["status"] == "logged"
    assert len(bot.saved()) == 1

    # Duplicate ref/text is ignored safely.
    dup = api.handle(
        "POST",
        "/api/inbound/sms",
        {},
        {"x-sms-secret": "sms-hook-secret-123"},
        json.dumps({"text": sms1}).encode(),
        NOW,
    )
    assert json.loads(dup.body)["status"] == "duplicate"
    assert len(bot.saved()) == 1

    # Account opening balance is untouched; bank_snapshot is stored & home computes cash footnote.
    assert store.get("accounts", "cash")["opening_balance_pt"] == 25000_00
    home_res = api.handle("GET", "/api/home", {}, {"origin": BASE, "cookie": cookie}, b"", NOW)
    home = json.loads(home_res.body)
    assert home["bank_snapshot"]["balance_pt"] == 24000_00
    # 25,000 - 86 = 24,914 total money; bank has 24,000 -> ~914 EGP est cash.
    assert home["bank_snapshot"]["estimated_cash_pt"] == 914_00

    # ATM withdrawal on a single combined account updates bank_snapshot only without logging fake spend.
    atm_sms = "Cash withdrawal EGP 500.00 card ***1234 ATM 15/10/2026 available balance EGP 23500.00 Ref 111333"
    responses[atm_sms] = _sms_res(
        amount=500.0,
        merchant="ATM",
        balance=23500.0,
        reference="111333",
        kind_hint="atm_withdrawal",
    )
    atm_r = api.handle(
        "POST",
        "/api/inbound/sms",
        {},
        {"x-sms-secret": "sms-hook-secret-123"},
        json.dumps({"text": atm_sms}).encode(),
        NOW,
    )
    assert json.loads(atm_r.body)["status"] == "balance_only"
    assert len(bot.saved()) == 1  # No new spending row!
    home2 = json.loads(
        api.handle("GET", "/api/home", {}, {"origin": BASE, "cookie": cookie}, b"", NOW).body
    )
    assert home2["bank_snapshot"]["balance_pt"] == 23500_00
    assert home2["bank_snapshot"]["estimated_cash_pt"] == 1414_00

    # Foreign currency goes to persistent confirmation proposal, never silently logged as EGP.
    fx_sms = "Card ***1234 debited USD 20.00 at CloudHost on 15/10/2026 Ref 111444"
    responses[fx_sms] = _sms_res(
        amount=20.0, merchant="CloudHost", currency="USD", reference="111444"
    )
    fx_r = api.handle(
        "POST",
        "/api/inbound/sms",
        {},
        {"x-sms-secret": "sms-hook-secret-123"},
        json.dumps({"text": fx_sms}).encode(),
        NOW,
    )
    assert json.loads(fx_r.body)["status"] == "confirm"
    assert len(bot.saved()) == 1
    props = store.rows("proposals", "status eq 'open'")
    assert any(p["type"] == "sms_confirm" for p in props)


def test_bidirectional_approximate_matching_both_directions(store):
    store.merge(
        "accounts",
        "cash",
        {
            "name": "فلوس",
            "type": "cash",
            "opening_balance_pt": 5000_00,
            "is_default": True,
            "archived": False,
        },
    )
    responses = {}
    bot, api, _cookie = _sms_client(store, read_sms=lambda text: responses[text])

    # Direction 1: Manual entry logged first ("85 coffee" -> ~85), then bank SMS arrives with exact 86.00 EGP at DealApp.
    bot.say("85 قهوة", add(85, "قهوة", category="أكل › قهوة"))
    assert len(bot.saved()) == 1
    manual_id = bot.saved()[0]["RowKey"]

    sms_coffee = "Debited by 86.00 EGP at DealApp on 15/10/2026 available EGP 4914.00 Ref 222111"
    responses[sms_coffee] = _sms_res(
        amount=86.0, merchant="DealApp", balance=4914.0, reference="222111", time="12:15"
    )
    r1 = api.handle(
        "POST",
        "/api/inbound/sms",
        {},
        {"x-sms-secret": "sms-hook-secret-123"},
        json.dumps({"text": sms_coffee}).encode(),
        NOW + timedelta(minutes=15),
    )
    assert json.loads(r1.body)["status"] == "matched"
    assert len(bot.saved()) == 1  # Merged, not duplicated!
    merged = store.get("transactions", manual_id)
    assert merged["amount_pt"] == 8600
    assert merged["note"] == "قهوة"
    assert merged["category"] == "أكل › قهوة"
    assert merged["sms_matched"] is True
    assert merged["sms_ref"] == "222111"

    # Direction 2: Bank SMS arrives first (418.00 EGP at FAWRY*ALNOUR MARKET), then user says "420 alnour groceries" later.
    sms_market = "Debited by 418.00 EGP at FAWRY*ALNOUR MARKET on 15/10/2026 Ref 222333"
    responses[sms_market] = _sms_res(
        amount=418.0, merchant="FAWRY*ALNOUR MARKET", reference="222333", time="14:00"
    )
    r2 = api.handle(
        "POST",
        "/api/inbound/sms",
        {},
        {"x-sms-secret": "sms-hook-secret-123"},
        json.dumps({"text": sms_market}).encode(),
        NOW + timedelta(hours=2),
    )
    assert json.loads(r2.body)["status"] == "logged"
    assert len(bot.saved()) == 2
    sms_row = max(bot.saved(), key=lambda x: x["RowKey"] if x["RowKey"] != manual_id else "")
    assert sms_row["amount_pt"] == 41800

    bot.say(
        "420 من النور بقالة",
        result(items=[item(420, "بقالة النور", category="أكل › بقالة") | {"merchant": "AlNour"}]),
    )
    assert len(bot.saved()) == 2  # Still 2 entries total (merged cleanly instead of duplicating!)
    merged2 = store.get("transactions", sms_row["RowKey"])
    assert merged2["amount_pt"] == 41800  # Preserved exact bank decimal amount
    assert merged2["category"] == "أكل › بقالة"
    assert merged2["sms_matched"] is True


def test_bidirectional_reimbursement_detection_income_hold_approval_and_notify_setting(store):
    store.merge(
        "state",
        "config",
        {
            "budget_mode": "income",
            "pool_start": "2026-10-01",
            "pool_opening_pt": 0,
            "sms_notify": "confirm",
        },
    )
    store.merge(
        "accounts",
        "cash",
        {
            "name": "فلوس",
            "type": "cash",
            "opening_balance_pt": 1000_00,
            "is_default": True,
            "archived": False,
        },
    )
    notes = []
    responses = {}
    bot, api, cookie = _sms_client(
        store,
        read_sms=lambda text: responses[text],
        notify=lambda msg, **kw: notes.append((msg, kw)),
    )

    # Settings API exposes & updates sms_notify ("all" | "confirm" | "off").
    s0 = json.loads(
        api.handle("GET", "/api/settings", {}, {"origin": BASE, "cookie": cookie}, b"", NOW).body
    )
    assert s0["sms_notify"] == "confirm"

    # Step 1: Outbound payment for Internet bill (fixed or free: 570.00 EGP at NetISP-Pre).
    sms_out = "Debited by 570.00 EGP at NetISP-Pre on 15/10/2026 available EGP 430.00 Ref 333111"
    responses[sms_out] = _sms_res(
        amount=570.0,
        merchant="NetISP-Pre",
        category="فواتير",
        balance=430.0,
        reference="333111",
        time="16:00",
    )
    api.handle(
        "POST",
        "/api/inbound/sms",
        {},
        {"x-sms-secret": "sms-hook-secret-123"},
        json.dumps({"text": sms_out}).encode(),
        NOW + timedelta(hours=4),
    )
    # Because sms_notify == "confirm", normal log sent NO Telegram push!
    assert len(notes) == 0

    # Step 2: Inbound InstaPay transfer 570 EGP from Family Member A arrives 1h later.
    sms_in = "Credit InstaPay 570 EGP from Family Member A Ref 333222"
    responses[sms_in] = _sms_res(
        direction="income",
        amount=570.0,
        merchant="Family Member A",
        payee="Family Member A",
        reference="333222",
        time="17:00",
        kind_hint="transfer_in",
    )
    r_in = api.handle(
        "POST",
        "/api/inbound/sms",
        {},
        {"x-sms-secret": "sms-hook-secret-123"},
        json.dumps({"text": sms_in}).encode(),
        NOW + timedelta(hours=5),
    )
    body_in = json.loads(r_in.body)
    assert body_in["status"] == "reimburse_proposed"

    # Reimbursement candidate suppresses Income Mode split proposal and creates sms_reimburse proposal.
    open_props = store.rows("proposals", "status eq 'open'")
    reimburse_prop = next(p for p in open_props if p["type"] == "sms_reimburse")
    assert not any(p["type"] == "allocation" for p in open_props)
    # Confirmation notification WAS sent because sms_notify == "confirm", with approve/reject buttons!
    assert len(notes) == 1
    assert notes[0][1].get("reply_markup")

    # Approve via web Inbox route (must work even when agent is None!).
    inbox = json.loads(
        api.handle("GET", "/api/inbox", {}, {"origin": BASE, "cookie": cookie}, b"", NOW).body
    )
    assert any(p["id"] == reimburse_prop["RowKey"] for p in inbox["proposals"])
    app_r = api.handle(
        "POST",
        f"/api/proposals/{reimburse_prop['RowKey']}/approve",
        {},
        {"origin": BASE, "cookie": cookie},
        b"{}",
        NOW,
    )
    assert app_r.status == 200

    # Verify both transactions linked, my_share_pt = 0 (net 0 spending!), and person balance = 0.
    live = bot.saved()
    assert len(live) == 2
    assert all(row["my_share_pt"] == 0 for row in live)
    assert any(row.get("reimbursed_by") for row in live)
    assert any(row.get("reimbursed_of") and row["kind"] == "from_person" for row in live)
    assert (
        policy.person_balances(live) == {"familymembera": 0}
        or sum(policy.person_balances(live).values()) == 0
    )
    assert policy.account_balances(bot.core.read_accounts(), live)["cash"] == 1000_00

    # Switching sms_notify to "off" suppresses even confirmation Telegram pushes.
    upd_s = api.handle(
        "PATCH",
        "/api/settings",
        {},
        {"origin": BASE, "cookie": cookie},
        json.dumps({"sms_notify": "off"}).encode(),
        NOW,
    )
    assert upd_s.status == 200
    notes.clear()
    fx2 = "Card ***1234 debited EUR 15.00 at MetroEU on 15/10/2026 Ref 444555"
    responses[fx2] = _sms_res(amount=15.0, merchant="MetroEU", currency="EUR", reference="444555")
    api.handle(
        "POST",
        "/api/inbound/sms",
        {},
        {"x-sms-secret": "sms-hook-secret-123"},
        json.dumps({"text": fx2}).encode(),
        NOW + timedelta(hours=6),
    )
    assert notes == []


def test_manual_reimburse_undo_and_telegram_proposal_buttons(store):
    store.merge(
        "accounts",
        "cash",
        {
            "name": "فلوس",
            "type": "cash",
            "opening_balance_pt": 2000_00,
            "is_default": True,
            "archived": False,
        },
    )
    responses = {}
    bot, api, cookie = _sms_client(store, read_sms=lambda text: responses[text])

    # Manual expense + inbound transfer within tolerance: manual reimburse endpoint links & undoes cleanly.
    exp = json.loads(
        api.handle(
            "POST",
            "/api/entries",
            {},
            {"origin": BASE, "cookie": cookie},
            json.dumps({"amount": 570, "note": "Internet bill", "kind": "fixed"}).encode(),
            NOW,
        ).body
    )
    trf = json.loads(
        api.handle(
            "POST",
            "/api/entries",
            {},
            {"origin": BASE, "cookie": cookie},
            json.dumps({"amount": 570, "note": "Family Member B", "kind": "income"}).encode(),
            NOW,
        ).body
    )
    eid, tid = exp["entry"]["id"], trf["entry"]["id"]

    cands = json.loads(
        api.handle(
            "GET", f"/api/entries/{eid}/reimburse", {}, {"origin": BASE, "cookie": cookie}, b"", NOW
        ).body
    )
    assert any(c["id"] == tid for c in cands["candidates"])

    linked = json.loads(
        api.handle(
            "POST",
            f"/api/entries/{eid}/reimburse",
            {},
            {"origin": BASE, "cookie": cookie},
            json.dumps({"transfer_id": tid, "person": "Family Member B"}).encode(),
            NOW,
        ).body
    )
    assert linked["ok"] is True
    assert linked["expense"]["my_share_pt"] == 0
    assert linked["expense"]["reimbursed_by"] == tid
    assert linked["transfer"]["kind"] == "from_person"

    undone = json.loads(
        api.handle(
            "POST",
            f"/api/runs/{linked['undo']['run_id']}/undo",
            {},
            {"origin": BASE, "cookie": cookie},
            b"{}",
            NOW,
        ).body
    )
    assert undone["undone"] >= 1
    assert store.get("transactions", eid)["reimbursed_by"] == ""
    assert store.get("transactions", tid)["kind"] == "income"

    # Uncertain approximate match (large ~8.8% diff > 5 EGP without merchant overlap) creates sms_match proposal
    # which can be approved via Telegram inline button prop_yes:<id> or rejected via prop_no:<id>.
    bot.say("1100 shop item", add(1100, "misc purchase"))
    manual_key = max(r["RowKey"] for r in bot.saved() if r["amount_pt"] == 110000)
    uncertain_sms = "Debited by 1010.00 EGP at Unrelated POS on 16/10/2026 Ref 555666"
    responses[uncertain_sms] = _sms_res(
        amount=1010.0, merchant="Unrelated POS", day=16, month=10, reference="555666"
    )
    r_unc = api.handle(
        "POST",
        "/api/inbound/sms",
        {},
        {"x-sms-secret": "sms-hook-secret-123"},
        json.dumps({"text": uncertain_sms}).encode(),
        NOW + timedelta(days=1),
    )
    body_unc = json.loads(r_unc.body)
    assert body_unc["status"] == "match_proposed"
    pid = body_unc["proposal_id"]

    tg_calls = []

    class Tg:
        def call(self, method, **params):
            tg_calls.append((method, params))
            return {"ok": True}

        def download(self, _fid):
            return b""

    telegram.handle_update(
        {
            "callback_query": {
                "id": "cb1",
                "data": f"prop_yes:{pid}",
                "message": {"message_id": 10, "chat": {"id": 7}},
            }
        },
        bot.core,
        Tg(),
        None,
        7,
        NOW,
    )
    assert store.get("proposals", pid)["status"] == "approved"
    assert store.get("transactions", manual_key)["amount_pt"] == 101000
    assert store.get("transactions", manual_key)["sms_matched"] is True

    # Test prop_no rejection path via Telegram button.
    fx3 = "Card ***1234 debited USD 30.00 at CloudSvc on 16/10/2026 Ref 666777"
    responses[fx3] = _sms_res(
        amount=30.0, merchant="CloudSvc", currency="USD", day=16, reference="666777"
    )
    r_fx = api.handle(
        "POST",
        "/api/inbound/sms",
        {},
        {"x-sms-secret": "sms-hook-secret-123"},
        json.dumps({"text": fx3}).encode(),
        NOW + timedelta(days=1),
    )
    pid2 = json.loads(r_fx.body)["proposal_id"]
    telegram.handle_update(
        {
            "callback_query": {
                "id": "cb2",
                "data": f"prop_no:{pid2}",
                "message": {"message_id": 11, "chat": {"id": 7}},
            }
        },
        bot.core,
        Tg(),
        None,
        7,
        NOW,
    )
    assert store.get("proposals", pid2)["status"] == "rejected"


def test_parser_closed_helpers_cover_alias_match_and_budget():
    seen = []

    class FakeMsg:
        def __init__(self, parsed):
            self.parsed = parsed

    class FakeChoice:
        def __init__(self, parsed):
            self.message = FakeMsg(parsed)

    class FakeComp:
        def __init__(self, parsed):
            self.choices = [FakeChoice(parsed)]
            self.usage = {"tokens": 10}

    class FakeCompletions:
        def parse(self, **kwargs):
            seen.append(kwargs)
            schema = kwargs["response_format"]
            if schema is parser.MerchantAliasMatch:
                return FakeComp(schema(merchant_key="alnour", confidence="high"))
            if schema is parser.SmsMatchDecision:
                return FakeComp(schema(match_id="m1", confidence="high"))
            return FakeComp(
                schema(
                    free_egp=100,
                    fixed_egp=50,
                    invest_egp=20,
                    safety_egp=30,
                    goals=[],
                    explanation="ok",
                )
            )

    class FakeChat:
        def __init__(self):
            self.completions = FakeCompletions()

    class FakeClient:
        def __init__(self):
            self.chat = FakeChat()

    usages = []
    client = FakeClient()
    m_res = parser.match_merchant_alias(
        client, "dep", "FAWRY*ALNOUR", [{"key": "alnour", "name": "النور"}], on_usage=usages.append
    )
    s_res = parser.match_sms_candidate(
        client, "dep", {"amount": 86}, [{"id": "m1", "amount": 85}], on_usage=usages.append
    )
    b_res = parser.suggest_budget_split(
        client,
        "dep",
        {
            "income_pt": 200_00,
            "mode": "monthly",
            "avg_fixed_pt": 50_00,
            "avg_free_pt": 50_00,
            "cash_pt": 100_00,
            "investments_pt": 0,
            "goals": [],
        },
        on_usage=usages.append,
    )
    assert m_res == {"merchant_key": "alnour", "confidence": "high", "name_en": "", "name_ar": ""}
    assert s_res == {"match_id": "m1", "confidence": "high"}
    assert b_res["free_egp"] == 100
    assert len(usages) == 3 and len(seen) == 3


def test_per_user_sms_key_routing_rotation_revocation_and_trace_privacy(store):
    from datetime import UTC, datetime
    from types import SimpleNamespace

    import jwt
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    from falousi.core import Core, Settings
    from falousi.storage.users import UserDirectory

    now_utc = datetime(2026, 11, 29, 20, 0, tzinfo=UTC)
    priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pub_pem = (
        priv.public_key()
        .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
        .decode("ascii")
    )
    users = UserDirectory(store.service)
    users.ensure_owner("admin@example.com", 111, now_utc)
    sara = users.create_invite("sara@example.com", now_utc, ai_cap_usd=5.0)
    base = "https://falousi.example"
    notified = []

    def make_rt(uid):
        u_store = store if uid == "owner" else store.for_user(uid)
        core = Core(u_store, lambda text, **kw: None, Settings(), seed=(uid == "owner"))
        return SimpleNamespace(
            user_id=uid,
            store=u_store,
            core=core,
            agent=None,
            read_photo=None,
            read_sms=lambda text: _sms_res(amount=250.0, payee="Uber", reference="SMS-SARA-1"),
            suggest_budget=None,
            notify=lambda msg, **kw: notified.append((uid, msg)),
        )

    owner_rt = make_rt("owner")
    api = webapi.WebApi(
        owner_rt.core,
        "",
        base,
        lambda *a: "",
        read_sms=owner_rt.read_sms,
        notify=owner_rt.notify,
        inbound_sms_secret="owner-env-sms-secret",
        clerk_jwt_key=pub_pem,
        super_admin_email="admin@example.com",
        allowed_chat_id=111,
        users=users,
        user_runtime=make_rt,
    )
    tok_sara = jwt.encode(
        {
            "sub": "ck_sara",
            "email": "sara@example.com",
            "azp": base,
            "iat": int(now_utc.timestamp()),
            "exp": int(now_utc.timestamp()) + 3600,
        },
        priv,
        algorithm="RS256",
    )

    # 1. Sara generates a personal SMS webhook key
    gen = api.handle(
        "POST",
        "/api/me/sms-token",
        {},
        {"origin": base, "authorization": f"Bearer {tok_sara}"},
        b"{}",
        now_utc,
    )
    assert gen.status == 200
    gen_data = json.loads(gen.body)
    key1 = gen_data["token"]
    assert key1.startswith("fls_sms_")
    assert gen_data["header"] == "X-SMS-Secret"
    assert gen_data["endpoint"] == f"{base}/api/inbound/sms"
    assert gen_data["user"]["sms_key_configured"] is True
    assert gen_data["user"]["sms_key_hint"] == gen_data["hint"]

    # GET /api/me exposes only hint, never raw token
    me_data = json.loads(
        api.handle("GET", "/api/me", {}, {"authorization": f"Bearer {tok_sara}"}, b"", now_utc).body
    )
    assert me_data["sms_key_configured"] is True
    assert me_data["sms_key_hint"] == gen_data["hint"]
    assert key1 not in json.dumps(me_data)

    # 2. Inbound SMS with Sara's X-SMS-Secret routes strictly into Sara's ledger with redacted trace
    sink = _FakeSink()
    with trace.request(sink, "sms", "POST /api/inbound/sms") as traced:
        sms_res = api.handle(
            "POST",
            "/api/inbound/sms",
            {},
            {"x-sms-secret": key1},
            json.dumps({"text": "Debited 250.00 EGP at Uber on card **1234"}).encode(),
            now_utc,
        )
    assert sms_res.status == 200
    assert json.loads(sms_res.body)["status"] == "logged"
    assert api.last_authenticated_user_id == sara["id"]
    assert traced.redacted is True
    assert notified == [(sara["id"], "من رسالة البنك: 250 ج على «Uber»")]
    assert len(store.for_user(sara["id"]).rows("transactions", "deleted eq false")) == 1
    assert store.rows("transactions", "deleted eq false") == []

    # 3. Legacy INBOUND_SMS_SECRET still routes to owner without interfering with Sara's ledger
    notified.clear()
    owner_sms = api.handle(
        "POST",
        "/api/inbound/sms",
        {},
        {"x-sms-secret": "owner-env-sms-secret"},
        json.dumps({"text": "Debited 250.00 EGP at Uber on card **1234"}).encode(),
        now_utc,
    )
    assert json.loads(owner_sms.body)["status"] == "logged"
    assert notified == [("owner", "من رسالة البنك: 250 ج على «Uber»")]
    assert len(store.rows("transactions", "deleted eq false")) == 1

    # 4. Rotating invalidates old key immediately; new key works; revoking disables all keys
    gen2 = json.loads(
        api.handle(
            "POST",
            "/api/me/sms-token",
            {},
            {"origin": base, "authorization": f"Bearer {tok_sara}"},
            b"{}",
            now_utc,
        ).body
    )
    key2 = gen2["token"]
    assert key2 != key1

    sink.saved.clear()
    with trace.request(sink, "sms", "POST /api/inbound/sms"):
        old_rej = api.handle(
            "POST",
            "/api/inbound/sms",
            {},
            {"x-sms-secret": key1},
            json.dumps({"text": "Debited 50 EGP at Cafe"}).encode(),
            now_utc,
        )
    assert old_rej.status == 200 and old_rej.body == b""
    assert sink.saved[0].outsider == "bad_secret"

    rev = api.handle(
        "DELETE",
        "/api/me/sms-token",
        {},
        {"origin": base, "authorization": f"Bearer {tok_sara}"},
        b"",
        now_utc,
    )
    assert rev.status == 200
    assert json.loads(rev.body)["sms_key_configured"] is False

    sink.saved.clear()
    with trace.request(sink, "sms", "POST /api/inbound/sms"):
        rev_rej = api.handle(
            "POST",
            "/api/inbound/sms",
            {},
            {"x-sms-secret": key2},
            json.dumps({"text": "Debited 50 EGP at Cafe"}).encode(),
            now_utc,
        )
    assert rev_rej.status == 200 and rev_rej.body == b""
    assert sink.saved[0].outsider == "bad_secret"
