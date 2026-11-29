"""Web port: login, cookies, origins and the JSON API, against real storage (SPEC section 12)."""

import gzip
import json
import re
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

import pytest
from helpers import NOW, Bot, add, item, result

from falousi import auth, webapi
from falousi.storage import export

SECRET = "test-session-secret"
BASE = "https://app.example"
PASSWORD = "a-long-test-password"
STORED_HASH = auth.hash_password(PASSWORD)


class Client:
    def __init__(self, store, password=None):
        self.bot = Bot(store)
        self.heard = "قهوة بخمسين"
        hashed = auth.hash_password(password) if password else STORED_HASH
        self.api = webapi.WebApi(
            self.bot.core,
            SECRET,
            BASE,
            lambda audio, content_type: self.heard,
            password_hash=hashed,
        )
        self.cookie = auth.session_cookie(SECRET, NOW).split(";")[0]

    def call(
        self, method, path, data=None, query=None, headers=None, at=NOW, raw=None, cookie=True
    ):
        sent = {"origin": BASE} | ({"cookie": self.cookie} if cookie else {}) | (headers or {})
        body = raw if raw is not None else json.dumps(data or {}).encode()
        return self.api.handle(method, path, query or {}, sent, body, at)

    def get(self, path, **kwargs):
        response = self.call("GET", f"/api/{path}", **kwargs)
        assert response.status == 200, path
        return json.loads(response.body)

    def post(self, path, data=None, method="POST", **kwargs):
        response = self.call(method, f"/api/{path}", data, **kwargs)
        assert response.status == 200, (path, response.body)
        return json.loads(response.body)


@pytest.fixture
def web(store):
    return Client(store)


# Login


def try_password(web, password, at=NOW, origin=BASE):
    body = urlencode({"password": password}).encode()
    return web.call("POST", "/login", raw=body, cookie=False, at=at, headers={"origin": origin})


def test_login_page_asks_for_a_password():
    html = webapi.LOGIN_PAGE.format(message="", form=webapi.LOGIN_FORM)
    assert 'type="password"' in html
    assert "token" not in html


def test_the_right_password_signs_in(web):
    answer = try_password(web, PASSWORD)
    assert answer.status == 303
    assert answer.headers["Location"] == "/"
    cookie = answer.headers["Set-Cookie"]
    for flag in ("HttpOnly", "Secure", "SameSite=Strict", "Max-Age=2592000"):
        assert flag in cookie
    assert web.call("GET", "/api/home", headers={"cookie": cookie.split(";")[0]}).status == 200


def test_a_wrong_password_gets_no_cookie(web):
    answer = try_password(web, "not-the-password")
    assert answer.status == 401
    assert "Set-Cookie" not in answer.headers
    assert "غلط" in answer.body.decode()


@pytest.mark.parametrize(
    "password", ["with space inside", "a&b=c+d%20e", "كلمة سر عربية", "quote'\"<>;"]
)
def test_any_characters_work_in_a_password(store, password):
    client = Client(store, password)
    assert try_password(client, password).status == 303
    assert try_password(client, password + "x").status == 401


def test_five_wrong_tries_lock_login_even_for_the_right_password(web):
    for _ in range(auth.MAX_FAILURES - 1):
        assert try_password(web, "wrong").status == 401
    answer = try_password(web, "wrong")
    assert answer.status == 429
    assert "15" in answer.body.decode()
    assert try_password(web, PASSWORD).status == 429


def test_the_lock_ends_and_a_right_password_clears_the_count(web):
    for _ in range(auth.MAX_FAILURES):
        try_password(web, "wrong")
    later = NOW + timedelta(minutes=auth.LOCK_MINUTES)
    assert try_password(web, PASSWORD, at=later).status == 303
    for _ in range(auth.MAX_FAILURES - 1):
        assert try_password(web, "wrong", at=later).status == 401
    assert try_password(web, PASSWORD, at=later).status == 303


def test_a_wrong_try_after_the_lock_ended_starts_counting_again(web):
    for _ in range(auth.MAX_FAILURES):
        try_password(web, "wrong")
    later = NOW + timedelta(minutes=auth.LOCK_MINUTES)
    assert try_password(web, "wrong", at=later).status == 401


def test_the_page_lets_a_browser_state_its_real_origin_on_the_login_form(web):
    """Browsers send "Origin: null" on form posts under no-referrer, which locked the owner out of the first release."""
    assert web.call("GET", "/login", cookie=False).headers["Referrer-Policy"] != "no-referrer"


def test_a_null_origin_stays_refused(web):
    assert try_password(web, PASSWORD, origin="null").status == 403


def test_login_from_another_site_is_refused_and_not_counted(web):
    for _ in range(auth.MAX_FAILURES + 1):
        assert try_password(web, "wrong", origin="https://evil.example").status == 403
    assert try_password(web, PASSWORD).status == 303


@pytest.mark.parametrize(
    "stored", ["", "@Microsoft.KeyVault(SecretUri=https://x/)", "scrypt$bad", "plain-text-password"]
)
def test_with_no_real_password_set_nobody_can_sign_in(store, stored):
    client = Client(store)
    client.api.password_hash = stored
    assert try_password(client, stored).status == 401
    assert try_password(client, "").status == 401


def test_only_a_salted_hash_is_kept():
    first, second = auth.hash_password(PASSWORD), auth.hash_password(PASSWORD)
    assert first != second
    assert PASSWORD not in first
    assert auth.password_matches(PASSWORD, first)
    assert auth.password_matches(PASSWORD, second)


def test_the_telegram_link_is_gone(web):
    reply = web.bot.command("/web").text
    assert "ابعت فويس" in reply
    assert "http" not in reply


def test_api_without_a_session_gets_an_empty_401(web):
    answer = web.call("GET", "/api/home", cookie=False)
    assert (answer.status, answer.body) == (401, b"")


def test_expired_and_forged_cookies_are_refused(web):
    later = NOW + timedelta(days=31)
    assert web.call("GET", "/api/home", at=later).status == 401
    assert (
        web.call("GET", "/api/home", headers={"cookie": "falousi_session=9999999999.forged"}).status
        == 401
    )
    other = auth.session_cookie("another-secret", NOW).split(";")[0]
    assert web.call("GET", "/api/home", headers={"cookie": other}).status == 401


def test_rotating_the_secret_logs_out(store):
    client = Client(store)
    client.api.secret = "rotated"
    assert client.call("GET", "/api/home").status == 401


def test_writes_need_a_matching_origin(web):
    assert (
        web.call(
            "POST", "/api/message", {"id": "1", "text": "x"}, headers={"origin": "https://evil"}
        ).status
        == 403
    )
    assert (
        web.call("POST", "/api/message", {"id": "1", "text": "x"}, headers={"origin": ""}).status
        == 403
    )


def test_every_response_has_security_headers(web):
    for answer in (web.call("GET", "/api/home"), web.call("GET", "/login"), web.call("GET", "/")):
        assert "default-src 'self'" in answer.headers["Content-Security-Policy"]
        assert answer.headers["Referrer-Policy"] == "same-origin"


def test_static_files_cannot_escape_the_build_folder(web, monkeypatch, tmp_path):
    (tmp_path / "index.html").write_text("app")
    (tmp_path.parent / "secret.txt").write_text("secret")
    monkeypatch.setattr(webapi, "DIST", tmp_path)
    assert web.call("GET", "/../secret.txt").body == b"app"
    assert web.call("GET", "/entries").body == b"app"


# Logging through the web


def test_message_goes_through_the_same_rules_and_dedupes(web):
    web.bot.scripted = add(50)
    first = web.post("message", {"id": "m1", "text": "قهوة بخمسين"})
    assert first["reply"].startswith("تمام. 50 ج")
    assert web.post("message", {"id": "m1", "text": "قهوة بخمسين"}) == first
    assert len(web.bot.saved()) == 1
    row = web.bot.saved()[0]
    assert (row["channel"], row["source"]) == ("web", "text")


def test_message_can_be_a_command(web):
    assert "الشهر ده" in web.post("message", {"id": "m1", "text": "/month"})["reply"]


def test_voice_upload(web):
    web.bot.scripted = add(50)
    headers = {"x-message-id": "v1", "x-seconds": "3", "content-type": "audio/webm"}
    answer = web.post("voice", raw=b"audio", headers=headers)
    assert answer["heard"] == "قهوة بخمسين"
    assert web.bot.saved()[0]["source"] == "voice"
    assert web.post("voice", raw=b"audio", headers=headers) == answer
    assert len(web.bot.saved()) == 1


def test_voice_limits_are_shared_with_telegram(web):
    too_long = web.post("voice", raw=b"audio", headers={"x-message-id": "v1", "x-seconds": "61"})
    assert "طويلة" in too_long["reply"]
    web.heard = " "
    assert (
        "مشكلة"
        in web.post("voice", raw=b"audio", headers={"x-message-id": "v2", "x-seconds": "3"})[
            "reply"
        ]
    )
    big = web.call(
        "POST",
        "/api/voice",
        raw=b"x" * (webapi.MAX_AUDIO_BYTES + 1),
        headers={"x-message-id": "v3"},
    )
    assert big.status == 400


# Entries


def test_form_entry_saves_without_asking_and_home_shows_it(web):
    answer = web.post(
        "entries", {"amount": 3000, "note": "كرسي", "kind": "free", "category": "بيت"}
    )
    assert answer["remaining_pt"] == 500000
    assert not web.bot.pending()
    home = web.get("home")
    assert (home["used_pt"], home["remaining_pt"], home["count"]) == (300000, 500000, 1)
    assert home["recent"][0]["note"] == "كرسي"
    assert home["guidance"]["safe_per_day_pt"] == 500000 // 17


def test_form_split_with_a_person(web):
    web.post(
        "entries", {"amount": 300, "note": "أكل", "others": [{"person": "أحمد", "amount": 200}]}
    )
    entry = web.get("entries")["entries"][0]
    assert (entry["amount_pt"], entry["my_share_pt"]) == (30000, 10000)
    assert entry["shares"] == [{"person": "احمد", "name": "أحمد", "pt": 20000}]
    assert web.get("people")["people"] == [{"key": "احمد", "name": "أحمد", "balance_pt": 20000}]


@pytest.mark.parametrize(
    "data",
    [
        {"amount": 0},
        {"amount": -5},
        {"amount": "abc"},
        {"amount": 50, "kind": "wrong"},
        {"amount": 50, "date": "soon"},
        {"amount": 50, "account": "missing"},
        {"amount": 50, "kind": "transfer"},
        {"amount": 50, "kind": "to_person"},
        {"amount": 50, "others": [{"person": "أحمد", "amount": 60}]},
    ],
)
def test_form_entry_rejects(web, data):
    assert web.call("POST", "/api/entries", data).status == 400
    assert not web.bot.saved()


def test_edit_and_delete_any_entry(web):
    web.post("entries", {"amount": 50, "note": "قهوة"})
    key = web.get("entries")["entries"][0]["id"]
    web.post(
        f"entries/{key}",
        {"amount": 75, "note": "شاي", "date": "2026-10-10", "kind": "fixed"},
        method="PATCH",
    )
    entry = web.get("entries")["entries"][0]
    assert (entry["amount_pt"], entry["note"], entry["date"], entry["kind"]) == (
        7500,
        "شاي",
        "2026-10-10",
        "fixed",
    )
    web.post(f"entries/{key}", method="DELETE")
    assert web.get("entries")["entries"] == []


def test_edit_cannot_shrink_below_other_peoples_parts(web):
    web.post(
        "entries", {"amount": 300, "note": "أكل", "others": [{"person": "أحمد", "amount": 200}]}
    )
    key = web.get("entries")["entries"][0]["id"]
    assert web.call("PATCH", f"/api/entries/{key}", {"amount": 100}).status == 400


def test_delete_removes_a_whole_group(web):
    web.post(
        "entries",
        {
            "amount": 250,
            "note": "أكل",
            "others": [{"person": "صاحبي", "amount": 100, "paid": True}],
        },
    )
    assert len(web.bot.saved()) == 2
    key = web.get("entries")["entries"][0]["id"]
    assert web.post(f"entries/{key}", method="DELETE")["removed"] == 2


def test_entries_by_month_and_all(web):
    web.post(
        "entries",
        {"amount": 10, "note": "قديم", "date": "2026-09-05"},
        at=datetime(2026, 9, 6, tzinfo=UTC),
    )
    web.post("entries", {"amount": 20, "note": "جديد"})
    assert [row["note"] for row in web.get("entries")["entries"]] == ["جديد"]
    assert [row["note"] for row in web.get("entries", query={"month": "2026-09"})["entries"]] == [
        "قديم"
    ]
    assert len(web.get("entries", query={"month": "all"})["entries"]) == 2
    assert web.call("GET", "/api/entries", query={"month": "nope"}).status == 400
    assert web.call("GET", "/api/entries", query={"from": "not-a-date"}).status == 400
    assert web.call("GET", "/api/entries", query={"to": "2026-02-30"}).status == 400


def test_export_csv_by_month_and_all(web):
    web.post("entries", {"amount": 20, "note": "قهوة"})
    answer = web.call("GET", "/api/export")
    assert answer.status == 200
    assert "text/csv" in answer.content_type
    assert "قهوة" in answer.body.decode("utf-8-sig")
    assert web.call("GET", "/api/export", query={"month": "nope"}).status == 400


def test_home_shows_a_waiting_question(web):
    web.bot.say("شحن", add(2200, "شحن"))
    assert "2,200" in web.get("home")["pending"]


# People


def test_forgiving_a_debt_becomes_my_spending(web):
    web.post("entries", {"amount": 200, "kind": "to_person", "person": "أحمد"})
    web.post("people/احمد/settle")
    assert web.get("people")["people"][0]["balance_pt"] == 0
    assert web.get("home")["used_pt"] == 20000
    assert web.call("POST", "/api/people/احمد/settle").status == 400


def test_keeping_held_money_costs_nothing_and_ends_the_debt(web):
    web.post("entries", {"amount": 300, "kind": "from_person", "person": "ماما"})
    web.post("people/ماما/settle")
    assert web.get("people")["people"][0]["balance_pt"] == 0
    assert web.get("home")["used_pt"] == 0
    assert (
        web.get("settings")["accounts"][1]["balance_pt"]
        + web.get("settings")["accounts"][0]["balance_pt"]
        == 30000
    )


# Planner


def goal(web, name, price):
    return web.post("goals", {"name": name, "price": price})["id"]


def test_goal_readiness_and_the_month_it_will_be_ready(web):
    chair = goal(web, "كرسي", 7500)
    web.post(
        "plans/2026-10",
        {"income": 20000, "free": 8000, "fixed": 2000, "goal_allocations": {chair: 3000}},
        method="PUT",
    )
    view = web.get("planner")
    entry = view["goals"][0]
    assert (entry["saved_pt"], entry["left_pt"], entry["ready"], entry["ready_month"]) == (
        300000,
        450000,
        False,
        "2026-12",
    )
    assert view["monthly_saving_pt"] == 1000000
    assert view["plan"]["free_pt"] == 800000
    later = datetime(2026, 11, 10, tzinfo=UTC)
    web.post(
        "plans/2026-11", {"free": 8000, "goal_allocations": {chair: 4500}}, method="PUT", at=later
    )
    assert web.get("planner", at=later)["goals"][0]["ready"]


def test_a_new_month_carries_the_split_and_stops_at_the_goals_price(web):
    chair = goal(web, "كرسي", 7500)
    guitar = goal(web, "جيتار", 25000)
    split = {
        "income": 20000,
        "fixed": 2000,
        "free": 8000,
        "safety": 1000,
        "goal_allocations": {chair: 5000, guitar: 1000},
    }
    web.post("plans/2026-10", split, method="PUT")
    later = datetime(2026, 11, 3, tzinfo=UTC)
    view = web.get("planner", at=later)
    assert view["plan"]["income_pt"] == 2000000
    assert view["plan"]["fixed_pt"] == 200000
    assert view["plan"]["goal_allocations"] == {chair: 250000, guitar: 100000}
    goals = {row["id"]: row for row in view["goals"]}
    assert goals[chair]["ready"]
    assert goals[guitar]["saved_pt"] == 200000


def test_goal_with_no_allocation_has_no_date(web):
    goal(web, "جيتار", 25000)
    entry = web.get("planner")["goals"][0]
    assert entry["ready_month"] is None
    assert not entry["ready"]


def test_goal_purchase_does_not_touch_the_free_number(web):
    chair = goal(web, "كرسي", 7500)
    web.post("entries", {"amount": 7500, "note": "كرسي", "kind": "goal", "goal_id": chair})
    assert web.get("home")["used_pt"] == 0
    web.post(f"goals/{chair}", {"status": "bought"}, method="PATCH")
    assert web.get("planner")["goals"][0]["status"] == "bought"


def test_saving_this_months_split_moves_the_free_number(web):
    web.post("plans/2026-10", {"free": 6000}, method="PUT")
    assert web.get("home")["budget_pt"] == 600000
    assert web.get("settings")["budget_pt"] == 600000


def test_paths_compare_side_by_side(web):
    web.post("entries", {"amount": 10000, "kind": "income", "note": "x"})
    web.post("accounts", {"name": "محفظة", "type": "investment"})
    web.post("valuations", {"account": "thndr", "value": 50000})
    web.post("plans/2026-10", {"income": 20000, "free": 8000, "fixed": 2000}, method="PUT")
    goal(web, "جيتار", 25000)
    web.post(
        "paths",
        {
            "name": "إجازة",
            "income_end_date": "2027-04-01",
            "monthly_cost": 3000,
            "upfront_cost": 5000,
            "months": 12,
        },
    )
    path = web.get("planner")["paths"][0]
    assert path["salaries_left"] == 6
    assert path["needed_pt"] == 4100000
    # 10,000 cash + 50,000 invested + 6 salaries x 10,000 saved
    assert path["normal"]["available_pt"] == 12000000
    assert path["normal"]["left_after_path_pt"] == 7900000
    assert path["normal"]["left_after_goals_pt"] == 5400000
    assert path["normal"]["runway_months"] == 38
    # Investments fall 20%, so 10,000 less
    assert path["investments_down"]["available_pt"] == 11000000
    assert path["investments_down"]["left_after_goals_pt"] == 4400000


def test_path_with_no_end_date_and_edits(web):
    key = web.post("paths", {"name": "مرتب مستمر", "months": 6, "monthly_cost": 0})["id"]
    web.post(f"paths/{key}", {"notes": "ملاحظة"}, method="PATCH")
    path = web.get("planner")["paths"][0]
    assert (path["salaries_left"], path["notes"], path["normal"]["runway_months"]) == (
        6,
        "ملاحظة",
        None,
    )
    web.post(f"paths/{key}", method="DELETE")
    assert web.get("planner")["paths"] == []


def test_people_balances_count_in_money_available(web):
    web.post("entries", {"amount": 1000, "kind": "income", "note": "x"})
    web.post("entries", {"amount": 400, "kind": "to_person", "person": "أحمد"})
    web.post("entries", {"amount": 100, "kind": "from_person", "person": "ماما"})
    money = web.get("planner")["money"]
    assert (money["cash_pt"], money["people_pt"], money["total_pt"]) == (70000, 30000, 100000)


# Settings


def test_budget_profile_accounts_and_limits(web):
    web.post("settings", {"budget": 9000, "profile": "ملاحظات"}, method="PATCH")
    settings = web.get("settings")
    assert (settings["budget_pt"], settings["profile"]) == (900000, "ملاحظات")
    key = web.post("accounts", {"name": "محفظة", "type": "wallet", "opening_balance": 100})["id"]
    web.post(f"accounts/{key}", {"opening_balance": 250, "is_default": True}, method="PATCH")
    accounts = {row["id"]: row for row in web.get("settings")["accounts"]}
    assert accounts[key]["balance_pt"] == 25000
    assert accounts[key]["is_default"]
    assert not accounts["cash"]["is_default"]
    web.post(f"accounts/{key}", {"name": "محفظة جديدة", "opening_balance": 0}, method="PATCH")
    edited_acc = {row["id"]: row for row in web.get("settings")["accounts"]}[key]
    assert (edited_acc["name"], edited_acc["opening_balance_pt"], edited_acc["balance_pt"]) == (
        "محفظة جديدة",
        0,
        0,
    )
    assert web.call("PATCH", f"/api/accounts/{key}", {"opening_balance": -5}).status == 400
    assert web.call("PATCH", f"/api/accounts/{key}", {"name": "   "}).status == 400
    web.bot.say("قهوة", add(50, category="قهوة"))
    web.post("categories/قهوه", {"limit": 40}, method="PATCH")
    assert web.get("settings")["categories"][0]["limit_pt"] == 4000
    assert "عدّيت حد" in web.bot.say("قهوة", add(50, category="قهوة"))


# Dashboards


def test_dashboard_numbers(web):
    day_5 = datetime(2026, 10, 5, 12, tzinfo=UTC)
    web.post(
        "entries",
        {"amount": 100, "note": "قهوة", "category": "قهوة", "date": "2026-10-02"},
        at=day_5,
    )
    web.post(
        "entries",
        {"amount": 50, "note": "قهوة", "category": "قهوة", "date": "2026-10-05"},
        at=day_5,
    )
    web.post(
        "entries", {"amount": 300, "note": "أكل", "category": "أكل", "date": "2026-10-05"}, at=day_5
    )
    web.post(
        "entries",
        {"amount": 1000, "note": "إيجار", "kind": "fixed", "date": "2026-10-05"},
        at=day_5,
    )
    web.post("settings", {"budget": 3100}, method="PATCH", at=day_5)
    data = web.get("dashboard", at=day_5)
    days = data["on_track"]["days"]
    assert [day["used_pt"] for day in days] == [0, 10000, 10000, 10000, 45000]
    assert days[-1]["pace_pt"] == 310000 * 5 // 31
    assert data["top_notes"][0] == {"note": "أكل", "total_pt": 30000, "count": 1}
    assert data["top_notes"][1] == {"note": "قهوة", "total_pt": 15000, "count": 2}
    assert data["categories"][0]["category"] == "أكل"
    assert data["history"][-1]["used_pt"] == 45000
    assert data["history"][-1]["fixed_pt"] == 100000
    assert len(data["history"]) == 12
    assert (data["used_pt"], data["fixed_pt"], data["remaining_pt"]) == (
        45000,
        100000,
        310000 - 45000,
    )
    assert data["months"][0] == "2026-10" and len(data["months"]) == 12
    assert data["money"]["cash_pt"] == -145000


def test_guidance_projects_from_day_five_and_finds_the_run_out_date(web):
    day_4 = datetime(2026, 10, 4, 12, tzinfo=UTC)
    day_10 = datetime(2026, 10, 10, 12, tzinfo=UTC)
    web.post("entries", {"amount": 4000, "note": "x", "date": "2026-10-04"}, at=day_4)
    assert web.get("home", at=day_4)["guidance"]["projected_pt"] is None
    guidance = web.get("home", at=day_10)["guidance"]
    assert guidance["projected_pt"] == 400000 * 31 // 10
    assert guidance["run_out_date"] == "2026-10-20"
    web.post("entries", {"amount": 3000, "note": "y", "date": "2026-10-10"}, at=day_10)
    guidance = web.get("home", at=day_10)["guidance"]
    assert guidance["projected_pt"] > 800000
    assert guidance["run_out_date"] == "2026-10-12"


# Investments


def test_trades_holdings_and_profit(web):
    web.post(
        "trades",
        {
            "ticker": "X",
            "side": "buy",
            "quantity": 10,
            "price": 100,
            "fees": 5,
            "date": "2026-10-01",
        },
    )
    web.post(
        "trades", {"ticker": "X", "side": "buy", "quantity": 10, "price": 200, "date": "2026-10-02"}
    )
    web.post(
        "trades",
        {
            "ticker": "X",
            "side": "sell",
            "quantity": 5,
            "price": 300,
            "fees": 10,
            "date": "2026-10-03",
        },
    )
    web.post("valuations", {"ticker": "X", "value": 4000})
    view = web.get("investments")
    position = view["holdings"][0]
    assert position["quantity"] == 15
    assert position["cost_pt"] == 225375
    assert position["realized_pt"] == 150000 - 1000 - 75125
    assert position["value_pt"] == 400000
    assert position["unrealized_pt"] == 400000 - 225375
    assert len(view["trades"]) == 3
    assert view["total_pt"] == 400000
    web.post(f"trades/{view['trades'][0]['id']}", method="DELETE")
    assert len(web.get("investments")["trades"]) == 2


@pytest.mark.parametrize(
    "data",
    [
        {"side": "hold", "ticker": "X", "quantity": 1, "price": 1},
        {"side": "buy", "ticker": "X", "quantity": 0, "price": 1},
    ],
)
def test_bad_trades_are_refused(web, data):
    assert web.call("POST", "/api/trades", data).status == 400


def test_voice_from_the_web_keeps_its_audio_format():
    import httpx

    from falousi.capture.transcribe import transcribe

    seen = []

    def handler(request):
        seen.append(request.read())
        return httpx.Response(200, json={"combinedPhrases": [{"text": "ok"}]})

    http = httpx.Client(transport=httpx.MockTransport(handler))
    transcribe(http, "https://x.openai.azure.com/openai/v1/", "k", b"a", "audio/webm;codecs=opus")
    assert b'filename="note.webm"' in seen[0]
    assert b"audio/webm" in seen[0]


def test_result_helper_stays_available():
    assert result("undo").intent == "undo"
    assert item(1)["amount"] == 1


# Bilingual AI translation & language detection tests


def test_translate_endpoint_seeded_terms(web):
    res = web.post(
        "translate",
        {"target": "en", "texts": ["أكل وشرب", "قهوة", "أحمد", "فلوس", "كاش", "COMI", "123"]},
    )
    tr = res["translations"]
    assert tr["أكل وشرب"] == "Food & Dining"
    assert tr["قهوة"] == "Coffee"
    assert tr["أحمد"] == "Ahmed"
    assert tr["فلوس"] == "Money"
    assert tr["كاش"] == "Cash"
    assert tr["COMI"] == "COMI"
    assert tr["123"] == "123"


def test_translate_endpoint_seeded_en_to_ar(web):
    res = web.post("translate", {"target": "ar", "texts": ["Coffee", "Money", "Cash", "Uber"]})
    tr = res["translations"]
    assert tr["Coffee"] == "قهوة"
    assert tr["Money"] == "فلوس"
    assert tr["Cash"] == "كاش"
    assert tr["Uber"] == "أوبر"


def test_translate_endpoint_validates_target(web):
    assert web.call("POST", "/api/translate", {"target": "fr", "texts": ["قهوة"]}).status == 400


def test_translate_batch_with_cache_and_mock_client(store):
    from types import SimpleNamespace

    from falousi import translate

    class MockCompletion:
        def __init__(self, items):
            self.choices = [
                SimpleNamespace(message=SimpleNamespace(parsed=SimpleNamespace(items=items)))
            ]
            self.usage = SimpleNamespace(prompt_tokens=10, completion_tokens=5, total_tokens=15)

    calls = []

    class MockCompletions:
        def parse(self, **kwargs):
            calls.append(kwargs)
            return MockCompletion(
                [
                    SimpleNamespace(index=0, translated="Large office party"),
                    SimpleNamespace(index=1, translated="Supermarket run"),
                ]
            )

    client = SimpleNamespace(chat=SimpleNamespace(completions=MockCompletions()))

    # First call calls mock client
    res1 = translate.translate_texts(
        client,
        "mock-deploy",
        ["عزومة مكتب كبيرة", "طلبات سوبرماركت للبيت"],
        target_lang="en",
        store=store,
    )
    assert res1["عزومة مكتب كبيرة"] == "Large office party"
    assert len(calls) == 1

    # Second call for the same string uses persistent cache without calling AI client
    res2 = translate.translate_texts(
        client,
        "mock-deploy",
        ["عزومة مكتب كبيرة"],
        target_lang="en",
        store=store,
    )
    assert res2["عزومة مكتب كبيرة"] == "Large office party"
    assert len(calls) == 1  # No second AI call


def test_english_confirmation_words_policy():
    from falousi.domain import policy

    assert policy.confirmation_word("yes") == "yes"
    assert policy.confirmation_word("y") == "yes"
    assert policy.confirmation_word("sure") == "yes"
    assert policy.confirmation_word("no") == "no"
    assert policy.confirmation_word("cancel") == "no"
    assert policy.confirmation_word("nope") == "no"


def test_message_with_lang_english(web):
    web.bot.scripted = add(50, "قهوة")
    res = web.post("message", {"id": "m-en-1", "text": "50 قهوة", "lang": "en"})
    assert "Saved" in res["reply"] or "left of" in res["reply"]


def test_entries_show_when_they_were_logged_in_cairo_time():
    from falousi.api import logged_cairo

    assert (
        logged_cairo("2026-11-04T19:40:00+00:00") == "2026-11-04 21:40"
    )  # Cairo is UTC+2 in winter
    assert (
        logged_cairo("2026-07-01T22:30:00+00:00") == "2026-07-02 01:30"
    )  # UTC+3 in summer, past midnight
    assert logged_cairo("") == ""


def test_backup_json_downloads_restorable_binary_snapshot(web, store):
    web.post("settings", {"budget": 9000}, method="PATCH")
    web.post("entries", {"amount": 75, "note": "فطور", "category": "أكل وشرب"})

    response = web.call("GET", "/api/backup")
    assert response.status == 200
    assert response.content_type == "application/octet-stream"
    assert (
        response.headers["Content-Disposition"]
        == 'attachment; filename="falousi-backup-2026-10-15.json.gz"'
    )

    payload = json.loads(gzip.decompress(response.body))["tables"]
    assert "transactions" in payload and len(payload["transactions"]) == 1
    assert "state" in payload

    web.post("reset", {"confirm": "RESET"})
    assert export.is_empty(store)

    export.restore(store, response.body)
    assert web.get("settings")["budget_pt"] == 900000
    assert [row["note"] for row in web.get("entries")["entries"]] == ["فطور"]


def test_reset_all_requires_confirmation_and_wipes_everything_cleanly(web, store):
    web.post("settings", {"budget": 7500}, method="PATCH")
    web.post("entries", {"amount": 120, "note": "قهوة", "category": "أكل وشرب"})
    web.post("dashboard/prefs", {"activePreset": "deep"}, method="PUT")
    web.bot.core.examples("قهوة")  # prime cached _learned snapshot
    assert web.bot.core._learned is not None

    assert web.call("POST", "/api/reset", {}).status == 400
    assert web.call("POST", "/api/reset", {"confirm": "no"}).status == 400
    assert not export.is_empty(store)

    wiped = web.post("reset", {"confirm": "reset"})
    assert wiped == {"ok": True}
    assert export.is_empty(store)
    assert web.bot.core._learned is None

    home = web.get("home")
    assert home["recent"] == []
    assert home["used_pt"] == 0
    settings = web.get("settings")
    assert {(row["id"], row["name"]) for row in settings["accounts"]} == {
        ("cash", "فلوس"),
        ("thndr", "ثاندر"),
    }

    # Immediate entry after reset also re-seeds starter accounts without requiring settings/home first.
    web.post("reset", {"confirm": "RESET"})
    assert export.is_empty(store)
    created = web.post("entries", {"amount": 40, "note": "مياه"})
    assert "remaining_pt" in created
    assert [row["note"] for row in web.get("entries")["entries"]] == ["مياه"]


def test_dashboard_ranges_filters_basis_and_analytics_breakdowns(web):
    web.post("settings", {"budget": 10000}, method="PATCH")
    bank_id = web.post("accounts", {"name": "بنك", "type": "bank"})["id"]
    # Default month is 2026-10 (NOW = 2026-10-15 Cairo)
    web.post(
        "entries",
        {
            "amount": 300,
            "note": "غدا شير",
            "category": "أكل وشرب › عشاء",
            "account": "cash",
            "date": "2026-10-10",
            "others": [{"person": "أحمد", "amount": 200}],
        },
    )
    web.post(
        "entries",
        {
            "amount": 80,
            "note": "قهوة الصبح",
            "category": "أكل وشرب › قهوة",
            "account": "cash",
            "date": "2026-10-11",
        },
    )
    web.post(
        "entries",
        {
            "amount": 80,
            "note": "قهوة الصبح",
            "category": "أكل وشرب › قهوة",
            "account": "cash",
            "date": "2026-10-12",
        },
    )
    web.post(
        "entries",
        {
            "amount": 2000,
            "note": "إيجار",
            "kind": "fixed",
            "account": bank_id,
            "date": "2026-10-01",
        },
    )
    web.post(
        "entries",
        {
            "amount": 500,
            "note": "صندوق سفر",
            "kind": "goal",
            "account": bank_id,
            "date": "2026-10-05",
        },
    )
    web.post(
        "entries",
        {
            "amount": 15000,
            "note": "مرتب",
            "kind": "income",
            "account": bank_id,
            "date": "2026-10-01",
        },
    )
    # Prior month, ~45d ago, and earlier in YTD
    web.post(
        "entries",
        {
            "amount": 450,
            "note": "بقالة سبتمبر",
            "category": "تسوق",
            "account": "cash",
            "date": "2026-09-20",
        },
    )
    web.post(
        "entries",
        {
            "amount": 600,
            "note": "صيانة أغسطس",
            "category": "مواصلات",
            "account": bank_id,
            "date": "2026-08-25",
        },
    )
    web.post(
        "entries",
        {
            "amount": 1200,
            "note": "سفر فبراير",
            "category": "تسوق",
            "account": bank_id,
            "date": "2026-02-14",
        },
    )

    default_dash = web.get("dashboard")
    assert default_dash["period"]["range"] == "month"
    assert (default_dash["period"]["from"], default_dash["period"]["to"]) == (
        "2026-10-01",
        "2026-10-15",
    )
    # Default kind=free, basis=mine => 100 (my_share of 300) + 80 + 80 = 260 EGP (26000 pt)
    assert default_dash["summary"]["spend_pt"] == 26000
    assert default_dash["summary"]["fixed_pt"] == 200000
    assert default_dash["summary"]["goal_pt"] == 50000
    assert default_dash["summary"]["income_pt"] == 1500000
    assert default_dash["summary"]["outflow_pt"] == 276000
    assert default_dash["summary"]["net_saved_pt"] == 1224000
    assert default_dash["summary"]["savings_rate_pct"] == 81.6
    assert default_dash["summary"]["entry_count"] == 3
    assert default_dash["summary"]["prev"]["spend_pt"] == 45000
    assert default_dash["series"]["granularity"] == "day"
    assert [d["day"] for d in default_dash["by_weekday"]] == [
        "sat",
        "sun",
        "mon",
        "tue",
        "wed",
        "thu",
        "fri",
    ]
    assert len(default_dash["filter_options"]["accounts"]) == 3

    # gross basis includes friend's 200 EGP share (300 + 80 + 80 = 460 EGP)
    gross = web.get("dashboard", query={"basis": "gross"})
    assert gross["summary"]["spend_pt"] == 46000

    # multi-kind + account + sort=count + limit=5 + window=3
    multi = web.get(
        "dashboard",
        query={"kinds": "free,fixed,goal", "sort": "count", "limit": "5", "window": "3"},
    )
    assert multi["summary"]["spend_pt"] == 276000
    assert len(multi["history"]) == 3
    assert len(multi["net_worth"]) == 3
    assert multi["top_notes"][0]["note"] == "قهوة الصبح"
    assert multi["top_notes"][0]["count"] == 2

    # parent category filter matches nested subcategory rows
    cat_filtered = web.get("dashboard", query={"category": "أكل وشرب", "account": "cash"})
    assert cat_filtered["summary"]["spend_pt"] == 26000
    assert cat_filtered["categories"][0]["name"] == "أكل وشرب"

    # other accounts + range presets
    bank_fixed = web.get("dashboard", query={"kinds": "fixed,goal", "account": bank_id})
    assert bank_fixed["summary"]["spend_pt"] == 250000
    assert [row["id"] for row in bank_fixed["by_account"] if row["spend_pt"] > 0] == [bank_id]

    last_m = web.get("dashboard", query={"range": "last_month"})
    assert (last_m["period"]["from"], last_m["period"]["to"]) == ("2026-09-01", "2026-09-30")
    assert last_m["summary"]["spend_pt"] == 45000

    r30 = web.get("dashboard", query={"range": "30d"})
    assert r30["summary"]["spend_pt"] == 26000 + 45000

    r90 = web.get("dashboard", query={"range": "90d"})
    assert r90["summary"]["spend_pt"] == 26000 + 45000 + 60000
    assert r90["series"]["granularity"] == "day"

    ytd = web.get("dashboard", query={"range": "ytd"})
    assert ytd["period"]["from"] == "2026-01-01"
    assert ytd["summary"]["spend_pt"] == 26000 + 45000 + 60000 + 120000

    all_range = web.get("dashboard", query={"range": "all"})
    assert all_range["series"]["granularity"] == "week"
    assert all_range["summary"]["spend_pt"] == 251000

    multi_year = web.get(
        "dashboard", query={"range": "custom", "from": "2025-05-01", "to": "2026-10-15"}
    )
    assert multi_year["series"]["granularity"] == "month"

    custom = web.get(
        "dashboard", query={"range": "custom", "from": "2026-09-01", "to": "2026-10-11"}
    )
    assert custom["summary"]["spend_pt"] == 45000 + 10000 + 8000

    # Validation checks
    for bad_query in (
        {"range": "weekly"},
        {"range": "custom", "from": "2026-10-12", "to": "2026-10-01"},
        {"range": "custom", "from": "2026-10-01"},
        {"window": "7"},
        {"kinds": "bogus"},
        {"basis": "net"},
        {"limit": "99"},
        {"sort": "date"},
        {"account": "missing"},
    ):
        assert web.call("GET", "/api/dashboard", query=bad_query).status == 400, bad_query


def test_dashboard_prefs_round_trip_and_validation(web):
    assert web.get("dashboard")["prefs"] is None

    payload = {
        "version": 1,
        "activePreset": "deep",
        "filters": {"range": "90d", "kinds": ["free", "fixed"]},
        "chartModes": {"pace": "daily", "categories": "donut"},
        "widgets": [{"id": "pace", "visible": True, "width": "full"}],
        "kpis": ["netWorth", "periodSpend"],
        "unknownField": "should-be-dropped",
    }
    saved = web.post("dashboard/prefs", payload, method="PUT")
    assert saved["ok"] is True
    assert "unknownField" not in saved["prefs"]
    assert saved["prefs"]["activePreset"] == "deep"
    assert web.get("dashboard")["prefs"]["chartModes"]["categories"] == "donut"

    assert web.call("PUT", "/api/dashboard/prefs", raw=b"[]").status == 400


def test_server_timing_header_present_with_numbers_only(web):
    web.post("entries", {"amount": 85, "note": "قهوة مخصوصة", "category": "أكل وشرب"})
    response = web.call("GET", "/api/home")
    assert response.status == 200
    header = response.headers.get("Server-Timing", "")
    assert header
    match = re.fullmatch(
        r'total;dur=(\d+(?:\.\d+)?), store;desc="(\d+)";dur=(\d+(?:\.\d+)?)', header
    )
    assert match is not None, f"unexpected Server-Timing format: {header!r}"
    total_ms, reads, store_ms = float(match.group(1)), int(match.group(2)), float(match.group(3))
    assert total_ms >= 0.0
    assert reads >= 1
    assert store_ms >= 0.0
    for forbidden in ("transactions", "قهوة", "85"):
        assert forbidden not in header

    assert web.call("PUT", "/api/dashboard/prefs", {"filters": {"pad": "x" * 16500}}).status == 400


def test_home_returns_on_track_and_top_four_active_goals(web):
    day_5 = datetime(2026, 10, 5, 12, tzinfo=UTC)
    web.post("settings", {"budget": 3100}, method="PATCH", at=day_5)
    web.post(
        "entries",
        {"amount": 100, "note": "قهوة", "category": "قهوة", "date": "2026-10-02"},
        at=day_5,
    )
    web.post(
        "entries",
        {"amount": 200, "note": "غدا", "category": "أكل وشرب", "date": "2026-10-05"},
        at=day_5,
    )

    for idx, prio in enumerate((5, 2, 4, 1, 3), start=1):
        web.post("goals", {"name": f"هدف {idx}", "price": idx * 1000, "priority": prio}, at=day_5)
    bought = web.post("goals", {"name": "هدف خلصان", "price": 500, "priority": 0}, at=day_5)["id"]
    web.post(f"goals/{bought}", {"status": "bought"}, method="PATCH", at=day_5)

    home = web.get("home", at=day_5)
    dash = web.get("dashboard", at=day_5)
    assert home["on_track"] == dash["on_track"]
    assert [g["priority"] for g in home["goals"]] == [1, 2, 3, 4]
    assert all(g["status"] == "active" for g in home["goals"])


def test_home_cache_hits_and_busts_on_account_write(web, store, monkeypatch):
    web.post("entries", {"amount": 50, "note": "مياه"})
    table_hits = {"accounts": 0, "categories": 0}
    for tbl in table_hits:
        client = store.tables[tbl]
        orig_list = client.list_entities

        def wrap_list(orig=orig_list, name=tbl):
            table_hits[name] += 1
            return orig()

        monkeypatch.setattr(client, "list_entities", wrap_list)

    store.bust_cache()
    first = web.call("GET", "/api/home")
    assert first.status == 200
    assert table_hits == {"accounts": 1, "categories": 1}

    second = web.call("GET", "/api/home")
    assert second.status == 200
    assert table_hits == {"accounts": 1, "categories": 1}
    first_reads = int(re.search(r'desc="(\d+)"', first.headers["Server-Timing"]).group(1))
    second_reads = int(re.search(r'desc="(\d+)"', second.headers["Server-Timing"]).group(1))
    assert second_reads < first_reads

    new_id = web.post("accounts", {"name": "محفظة إضافية", "type": "cash", "opening_balance": 250})[
        "id"
    ]
    after_post = web.get("home")
    assert table_hits["accounts"] == 2
    assert any(acc["id"] == new_id and acc["balance_pt"] == 25000 for acc in after_post["accounts"])

    store.merge("accounts", new_id, {"name": "محفظة معدلة"})
    after_merge = web.get("home")
    assert table_hits["accounts"] == 3
    assert any(
        acc["id"] == new_id and acc["name"] == "محفظة معدلة" for acc in after_merge["accounts"]
    )


def test_dashboard_uses_bounded_query_except_all_range(web, store, monkeypatch):
    web.post("entries", {"amount": 120, "note": "عشا", "date": "2026-10-10"})
    calls = []
    orig_since = store.transactions_since
    orig_rows = store.rows

    def spy_since(epoch_ms):
        calls.append(("since", epoch_ms))
        return orig_since(epoch_ms)

    def spy_rows(table, where=None):
        if table == "transactions" and where == "deleted eq false":
            calls.append(("full", table))
        return orig_rows(table, where)

    monkeypatch.setattr(store, "transactions_since", spy_since)
    monkeypatch.setattr(store, "rows", spy_rows)

    assert web.get("dashboard", query={"range": "month"})["summary"]["spend_pt"] == 12000
    assert any(kind == "since" for kind, _ in calls)
    assert not any(kind == "full" for kind, _ in calls)

    calls.clear()
    assert web.get("dashboard", query={"range": "all"})["summary"]["spend_pt"] == 12000
    assert any(kind == "full" for kind, _ in calls)


def test_edit_entry_supports_all_kinds_shares_to_account_and_person(web):
    web.post("accounts", {"name": "CIB", "type": "bank"})
    bank = next(acc["id"] for acc in web.get("settings")["accounts"] if acc["type"] == "bank")
    web.post("entries", {"amount": 500, "note": "خروجة", "account": "cash"})
    key = web.get("entries")["entries"][0]["id"]

    # Add and edit shared split portions
    web.post(f"entries/{key}", {"shares": [{"person": "سارة", "amount": 200}]}, method="PATCH")
    entry = web.get("entries")["entries"][0]
    assert entry["my_share_pt"] == 30_000
    assert entry["shares"][0]["pt"] == 20_000
    assert any(
        p["balance_pt"] == 20_000 for p in web.get("people")["people"] if p["name"] == "سارة"
    )

    # Reject shares exceeding amount
    assert (
        web.call(
            "PATCH", f"/api/entries/{key}", {"shares": [{"person": "سارة", "amount": 600}]}
        ).status
        == 400
    )

    # Clear shares
    web.post(f"entries/{key}", {"shares": []}, method="PATCH")
    entry = web.get("entries")["entries"][0]
    assert (entry["my_share_pt"], entry["shares"]) == (50_000, [])

    # Convert to transfer with to_account
    assert web.call("PATCH", f"/api/entries/{key}", {"kind": "transfer"}).status == 400
    assert (
        web.call("PATCH", f"/api/entries/{key}", {"kind": "transfer", "to_account": "cash"}).status
        == 400
    )
    web.post(f"entries/{key}", {"kind": "transfer", "to_account": bank}, method="PATCH")
    entry = web.get("entries")["entries"][0]
    assert (entry["kind"], entry["to_account"]) == ("transfer", bank)

    # Convert to to_person and from_person
    web.post(
        f"entries/{key}", {"kind": "to_person", "person": "عمر", "amount": 150}, method="PATCH"
    )
    entry = web.get("entries")["entries"][0]
    assert (entry["kind"], entry["amount_pt"], entry["my_share_pt"], entry["to_account"]) == (
        "to_person",
        15_000,
        0,
        "",
    )
    assert entry["shares"][0]["pt"] == 15_000

    web.post(f"entries/{key}", {"kind": "from_person", "person": "عمر"}, method="PATCH")
    entry = web.get("entries")["entries"][0]
    assert entry["kind"] == "from_person"
    assert entry["shares"][0]["pt"] == -15_000

    # Paid by other via edit
    web.post(
        f"entries/{key}",
        {
            "kind": "free",
            "amount": 150,
            "paid_by": "other",
            "shares": [{"person": "عمر", "amount": 150}],
        },
        method="PATCH",
    )
    entry = web.get("entries")["entries"][0]
    assert (entry["kind"], entry["amount_pt"], entry["my_share_pt"]) == ("free", 0, 15_000)
    assert entry["shares"][0]["pt"] == -15_000


def test_delete_and_restore_entry_restores_whole_group(web):
    web.post(
        "entries",
        {
            "amount": 250,
            "note": "أكل",
            "others": [{"person": "صاحبي", "amount": 100, "paid": True}],
        },
    )
    assert len(web.bot.saved()) == 2
    key = web.get("entries")["entries"][0]["id"]

    assert web.post(f"entries/{key}", method="DELETE") == {"ok": True, "removed": 2}
    assert web.get("entries")["entries"] == []

    assert web.post(f"entries/{key}/restore") == {"ok": True, "restored": 2}
    assert len(web.bot.saved()) == 2
    assert len(web.get("entries")["entries"]) == 2

    # Restoring a non-deleted or missing row fails 404
    assert web.call("POST", f"/api/entries/{key}/restore").status == 404
    assert web.call("POST", "/api/entries/missing123/restore").status == 404
