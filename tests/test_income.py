"""Income mode: the free number as a pool filled by splitting each income (SPEC section 8)."""

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
import test_session as session
from helpers import NOW, add, item, result
from test_agent import Model, tool_results
from test_web import Client

from falousi import planner
from falousi.agent import INCOME_TOOLS, Agent

TODAY = "2026-10-15"


def income(amount, note="شغل"):
    return result("income", [item(amount, note, "income")])


def got_paid(bot, amount, note="شغل", at=None):
    """Logs one income through the parser, confirming it when it is big enough to ask."""
    reply = bot.say("قبضت", income(amount, note), at=at)
    if "صح؟" in reply:
        reply = bot.say("أيوه", at=at)
    return next(row for row in bot.saved() if row["kind"] == "income")["RowKey"], reply


def allocation(income_id, free=None, fixed=None, invest=None, safety=None, goals=None):
    fields = {
        "type": "allocation",
        "income_id": income_id,
        "free": free,
        "fixed": fixed,
        "invest": invest,
        "safety": safety,
        "goals": goals,
    }
    base = {"income": None, "profile_text": None, "reason": "عشان المصاريف"}
    return ("CreateProposal", base | fields)


@pytest.fixture
def web(store):
    client = Client(store)
    client.sent = []
    client.store = store
    client.make = lambda *turns: Agent(client.bot.core, Model(*turns), "parse", client.sent.append)
    return client


def income_mode(web, at=NOW):
    web.post("settings", {"budget_mode": "income"}, method="PATCH", at=at)


def goal(web, name="لابتوب", price=20000):
    return web.post("goals", {"name": name, "price": price, "priority": 1})["id"]


# Pure math


def test_a_split_leaves_the_rest_unassigned():
    assert planner.check_split({"free": 300, "fixed": 200, "goals": {"g": 100}}, 1000, {"g"}) == 400
    assert planner.check_split({"free": 1000}, 1000, set()) == 0


@pytest.mark.parametrize(
    ("split", "error"),
    [
        ({"free": 1001}, "over income"),
        ({"free": 600, "goals": {"g": 500}}, "over income"),
        ({"free": -1}, "amount"),
        ({"goals": {"x": 1}}, "goal"),
        ({"free": 1.5}, "amount"),
    ],
)
def test_a_wrong_split_is_refused(split, error):
    with pytest.raises(ValueError, match=error):
        planner.check_split(split, 1000, {"g"})


def test_the_last_split_scales_to_a_new_income_in_whole_pounds():
    last = {
        "free": 500_000,
        "fixed": 300_000,
        "invest": 0,
        "safety": 100_000,
        "goals": {"g": 100_000, "gone": 50_000},
    }
    scaled = planner.scaled_split(last, 1_000_000, 333_333, {"g"})
    assert scaled == {
        "free": 166_600,
        "fixed": 99_900,
        "invest": 0,
        "safety": 33_300,
        "goals": {"g": 33_300},
    }
    assert planner.check_split(scaled, 333_333, {"g"}) >= 0
    assert planner.scaled_split(last, 0, 1000, {"g"})["free"] == 0


def test_runway_is_days_left_at_the_average_pace():
    assert planner.runway(300_000, 900_000, 30) == {"pace_per_day_pt": 30_000, "runway_days": 10}
    assert planner.runway(-5, 900_000, 30)["runway_days"] == 0
    assert planner.runway(300_000, 0, 30) == {"pace_per_day_pt": 0, "runway_days": None}


def test_goal_savings_count_income_splits_up_to_that_month():
    splits = [
        {"date": "2026-10-03", "goals": json.dumps({"g": 5000})},
        {"date": "2026-11-02", "goals": json.dumps({"g": 7000})},
    ]
    plans = [{"RowKey": "2026-10", "goal_allocations": json.dumps({"g": 1000})}]
    view = planner.goal_view(
        {"RowKey": "g", "name": "x", "price_pt": 20000}, plans, "2026-10", splits
    )
    assert view["saved_pt"] == 6000


# Mode switch


def test_monthly_is_the_default_and_switching_starts_the_pool_today(web):
    assert web.get("settings")["budget_mode"] == "monthly"
    assert web.get("home")["mode"] == "monthly"
    income_mode(web)
    settings = web.get("settings")
    assert (settings["budget_mode"], settings["pool_start"]) == ("income", TODAY)
    income_mode(web, at=NOW + timedelta(days=3))
    assert web.get("settings")["pool_start"] == TODAY  # same mode again keeps the pool
    assert web.call("PATCH", "/api/settings", {"budget_mode": "weekly"}).status == 400


def test_income_is_queued_for_splitting_only_in_income_mode(web):
    core = web.bot.core
    with core.collecting_income() as income:
        got_paid(web.bot, 1000)
    assert income == []
    income_mode(web)
    with core.collecting_income() as income:
        key, reply = got_paid(web.bot, 5000)
        web.bot.say("قهوة", add(50))
    assert reply == "تمام. دخل 5,000 ج."
    assert income == [key]


def test_a_form_income_is_queued_too(web):
    income_mode(web)
    with web.bot.core.collecting_income() as income:
        web.post("entries", {"kind": "income", "amount": 3000, "note": "مشروع"})
    assert len(income) == 1


# The pool


def test_the_pool_is_split_free_money_minus_free_spending_since_it_started(web):
    web.bot.say("قهوة", add(50), at=NOW - timedelta(days=2))  # before the pool: not counted
    income_mode(web)
    key, _ = got_paid(web.bot, 10000)
    home = web.get("home")
    assert (home["budget_pt"], home["used_pt"], home["remaining_pt"]) == (0, 0, 0)
    assert home["unsplit_pt"] == 1_000_000
    web.post(f"income/{key}/split", {"free": 4000, "fixed": 3000})
    assert web.bot.say("قهوة", add(100)) == "تمام. 100 ج على «قهوة».\nفاضل 3,900 ج من 4,000 ج."
    home = web.get("home")
    assert (
        home["mode"],
        home["pool_start"],
        home["budget_pt"],
        home["used_pt"],
        home["remaining_pt"],
    ) == ("income", TODAY, 400_000, 10_000, 390_000)
    assert home["unsplit_count"] == 0
    assert web.bot.say("لسه", add(30, offset=-5)).endswith(
        "(قبل ما الرقم الحر يبدأ، فمش محسوب منه.)"
    )


def test_the_pool_crosses_months(web):
    income_mode(web)
    key, _ = got_paid(web.bot, 10000)
    web.post(f"income/{key}/split", {"free": 5000})
    web.bot.say("قهوة", add(1000))
    later = NOW + timedelta(days=20)  # next calendar month
    assert (
        web.bot.say("قهوة", add(500), at=later)
        == "تمام. 500 ج على «قهوة».\nفاضل 3,500 ج من 5,000 ج."
    )


def test_remaining_and_month_answer_with_the_pool_and_runway(web):
    income_mode(web)
    key, _ = got_paid(web.bot, 10000)
    web.post(f"income/{key}/split", {"free": 6000})
    web.bot.say("فطار", add(1500, note="فطار"))
    web.bot.say("غدا", add(1500, note="غدا"))
    got_paid(web.bot, 500, note="رد فلوس")
    summary = "من 2026-10-15: صرفت 3,000 ج من 6,000 ج. فاضل 3,000 ج. (2 عملية)\nبالمعدل ده يكفّوا حوالي 30 يوم.\nفيه دخل لسه متقسمش: 500 ج. قسّمه من الموقع."
    assert web.bot.say("فاضل كام", result("remaining")) == summary
    assert web.bot.command("/month").text == summary
    guidance = web.get("home")["guidance"]
    assert guidance == {"pace_per_day_pt": 10_000, "runway_days": 30, "until": "2026-11-14"}


def test_no_spending_means_no_runway(web):
    income_mode(web)
    assert web.get("home")["guidance"]["runway_days"] is None
    assert "يكفّوا" not in web.bot.command("/month").text


def test_pool_alerts_fire_once_per_split_round(web):
    income_mode(web)
    first, _ = got_paid(web.bot, 1000)
    web.post(f"income/{first}/split", {"free": 1000})
    assert "80%" not in web.bot.say("أكل", add(700))
    assert web.bot.say("أكل", add(150)).endswith(
        "صرفت 80% من الرقم الحر من آخر تقسيمة. فاضل 150 ج."
    )
    assert "80%" not in web.bot.say("أكل", add(10))
    assert web.bot.say("أكل", add(200)).endswith(
        "الرقم الحر خلص وبقى بالسالب 60 ج. وقّف المصاريف الحرة لحد ما دخل جديد يتقسم."
    )
    assert "خلص" not in web.bot.say("أكل", add(10))
    second, _ = got_paid(web.bot, 1000, note="تاني")
    web.post(f"income/{second}/split", {"free": 1000})  # a new round: the pool holds 930 now
    assert "80%" in web.bot.say("أكل", add(750))


# Agent proposals


def test_each_income_gets_a_checked_split_proposal_in_chat_and_telegram(web):
    income_mode(web)
    laptop = goal(web)
    key, _ = got_paid(web.bot, 10000)
    agent = web.make(
        [
            allocation(
                key,
                free=4000,
                fixed=2500,
                invest=1000,
                safety=500,
                goals=[{"goal_id": laptop, "amount": 1500}],
            )
        ],
        "اقترحت",
    )
    text = agent.split_income(key, NOW)
    offered = {tool["name"] for tool in agent.client.calls[0]["tools"]}
    assert offered == {tool.__name__ for tool in INCOME_TOOLS}
    assert web.sent == [text]
    assert text.startswith(
        "دخل 10,000 ج. اقترحت تقسيمه كده:\n• حر: 4,000 ج\n• ثابت: 2,500 ج\n• استثمار: 1,000 ج\n• أمان: 500 ج\n• «لابتوب»: 1,500 ج\n• مش متقسم: 500 ج"
    )
    chat = json.loads(agent.web_chat(now=NOW).body)["messages"]
    assert chat[-1]["role"] == "assistant" and chat[-1]["text"] == text
    card = chat[-1]["proposals"][0]
    assert card["type"] == "allocation"
    assert card["payload"]["goals"] == [{"id": laptop, "name": "لابتوب", "pt": 150_000}]
    assert card["payload"]["unassigned"] == 50_000

    agent.web_approve(card["id"], now=NOW)
    row = web.store.get("allocations", key)
    assert (
        row["free_pt"],
        row["fixed_pt"],
        row["invest_pt"],
        row["safety_pt"],
        row["unassigned_pt"],
        row["source"],
    ) == (400_000, 250_000, 100_000, 50_000, 50_000, "ai")
    assert web.get("home")["budget_pt"] == 400_000
    saved = {g["id"]: g["saved_pt"] for g in web.get("planner")["goals"]}
    assert saved[laptop] == 150_000
    assert web.get("planner")["unsplit"] == []
    assert agent.split_income(key, NOW) == ""  # already split: no second run


@pytest.mark.parametrize(
    ("fields", "error"),
    [
        ({"free": 9000, "fixed": 2000}, "The amounts add up to more than the income."),
        ({"free": -10}, "Amounts can't be negative."),
        ({"goals": [{"goal_id": "nope", "amount": 10}]}, "Unknown or inactive goal id."),
    ],
)
def test_a_wrong_split_never_becomes_a_proposal(web, fields, error):
    income_mode(web)
    key, _ = got_paid(web.bot, 10000)
    agent = web.make([allocation(key, **fields)], "خلاص")
    agent.split_income(key, NOW)
    assert tool_results(agent.client) == [{"error": error}]
    assert web.store.rows("proposals") == []
    assert web.sent == [
        "سجلت دخل 10,000 ج، بس معرفتش أقترح تقسيمه دلوقتي. قسّمه من الموقع في المخطط."
    ]


def test_a_split_must_name_an_income_entry(web):
    income_mode(web)
    key, _ = got_paid(web.bot, 1000)
    web.bot.say("قهوة", add(50))
    coffee = next(row["RowKey"] for row in web.bot.saved() if row["kind"] == "free")
    agent = web.make(
        [allocation(coffee, free=10)], [allocation(key, free=100), allocation(key, free=100)], "x"
    )
    agent.split_income(key, NOW)
    results = tool_results(agent.client)
    assert results[0] == {"error": "income_id is not an income entry."}
    assert results[1] == {"ok": True}
    assert results[2] == {"error": "That income is already split or has a split waiting."}


def test_over_the_cap_no_run_and_the_owner_splits_it_by_hand(web, monkeypatch):
    monkeypatch.setenv("AI_MONTHLY_CAP_USD", "0")
    income_mode(web)
    key, _ = got_paid(web.bot, 2000)
    agent = web.make("x")
    agent.split_income(key, NOW)
    assert not agent.client.calls
    assert (
        web.sent[-1] == "سجلت دخل 2,000 ج، بس معرفتش أقترح تقسيمه دلوقتي. قسّمه من الموقع في المخطط."
    )


def test_monthly_mode_never_runs_a_split(web):
    key, _ = got_paid(web.bot, 2000)
    agent = web.make("x")
    assert agent.split_income(key, NOW) == ""
    assert not agent.client.calls and not web.sent


def test_the_mode_itself_can_be_proposed(web):
    agent = web.make(
        [
            (
                "CreateProposal",
                {
                    "type": "mode",
                    "mode": "income",
                    "free": None,
                    "income": None,
                    "fixed": None,
                    "invest": None,
                    "safety": None,
                    "profile_text": None,
                    "reason": "دخلك مش ثابت",
                },
            )
        ],
        "تمام",
    )
    agent.run("chat", "x", NOW)
    proposal = web.store.rows("proposals")[0]
    assert json.loads(proposal["payload"]) == {"mode": "income"}
    agent.web_approve(proposal["RowKey"], now=NOW)
    assert web.bot.core.mode() == "income"


def test_month_summary_tool_reports_the_pool(web):
    income_mode(web)
    key, _ = got_paid(web.bot, 3000)
    web.post(f"income/{key}/split", {"free": 3000})
    web.bot.say("قهوة", add(300))
    agent = web.make([("MonthSummary", {"month": None})], "x")
    agent.run("ask", "x", NOW, read_only=True)
    summary = tool_results(agent.client)[0]
    assert summary["mode"] == "income"
    assert (
        summary["split_into_free"],
        summary["used"],
        summary["remaining"],
        summary["days_it_lasts_at_that_pace"],
    ) == ("3,000", "300", "2,700", 270)


# Manual split


def test_the_manual_split_form_is_prefilled_from_the_last_split(web):
    income_mode(web)
    laptop = goal(web)
    first, _ = got_paid(web.bot, 10000)
    planner_view = web.get("planner")
    assert planner_view["budget_mode"] == "income"
    assert planner_view["unsplit"][0]["prefill"] == {
        "free": 0,
        "fixed": 0,
        "invest": 0,
        "safety": 0,
        "goals": {},
    }
    web.post(f"income/{first}/split", {"free": 5000, "fixed": 3000, "goals": {laptop: 1000}})
    second, _ = got_paid(web.bot, 4000, note="تاني")
    unsplit = web.get("planner")["unsplit"]
    assert [row["id"] for row in unsplit] == [second]
    assert unsplit[0]["prefill"] == {
        "free": 200_000,
        "fixed": 120_000,
        "invest": 0,
        "safety": 0,
        "goals": {laptop: 40_000},
    }
    splits = web.get("planner")["splits"]
    assert splits[0]["unassigned_pt"] == 100_000 and splits[0]["source"] == "manual"


def test_the_manual_split_is_checked(web):
    income_mode(web)
    key, _ = got_paid(web.bot, 1000)
    assert web.call("POST", f"/api/income/{key}/split", {"free": 1001}).status == 400
    assert web.call("POST", f"/api/income/{key}/split", {"free": -1}).status == 400
    assert web.call("POST", f"/api/income/{key}/split", {"goals": {"nope": 5}}).status == 400
    assert web.call("POST", "/api/income/nope/split", {"free": 1}).status == 400
    web.post(f"income/{key}/split", {"free": 0})  # nothing assigned: the income stops waiting
    assert web.call("POST", f"/api/income/{key}/split", {"free": 1}).status == 400


def test_a_manual_split_closes_the_waiting_proposal(web):
    income_mode(web)
    key, _ = got_paid(web.bot, 1000)
    web.api.agent = agent = web.make([allocation(key, free=500)], "x")
    agent.split_income(key, NOW)
    proposal = web.store.rows("proposals")[0]
    assert web.get("planner")["unsplit"][0]["proposal"] == proposal["RowKey"]
    web.post(f"income/{key}/split", {"free": 900})
    assert web.store.get("proposals", proposal["RowKey"])["status"] == "rejected"
    assert web.call("POST", f"/api/proposals/{proposal['RowKey']}/approve").status == 404


def test_income_mode_goals_fill_only_from_splits_in_a_new_month(web):
    laptop = goal(web)
    month = "2026-10"
    web.call("PUT", f"/api/plans/{month}", {"free": 8000, "goal_allocations": {laptop: 1000}})
    income_mode(web)
    later = NOW + timedelta(days=20)
    saved = {g["id"]: g["saved_pt"] for g in web.get("planner", at=later)["goals"]}
    assert (
        saved[laptop] == 100_000
    )  # October's plan only; November carries no plan money in income mode


# The queue path


def test_telegram_income_goes_through_the_work_queue(world, monkeypatch):
    built = session.function_app.deps()
    sent = []
    agent = Agent(built.core, Model(), "analysis", sent.append)
    monkeypatch.setattr(session.function_app, "deps", lambda: replace(built, agent=agent))
    built.core.set_mode("income", datetime.now(UTC))
    world.say("قبضت عشرة آلاف وستمية")
    world.type("أيوه")
    jobs = [json.loads(job) for job in world.queued]
    key = next(
        row["RowKey"] for row in built.core.store.rows("transactions") if row["kind"] == "income"
    )
    assert [job["income"] for job in jobs] == [[key]]
    agent.client.turns = [[allocation(key, free=5000)], "تمام"]
    message = SimpleNamespace(get_body=lambda: world.queued[-1].encode())
    session.function_app.answer_question.build().get_user_function()(message)
    assert sent[0].startswith(
        "دخل 10,600 ج. اقترحت تقسيمه كده:\n• حر: 5,000 ج\n• مش متقسم: 5,600 ج"
    )


world = session.world


# A split follows its income (review finding 1)


def test_a_split_stops_counting_when_its_income_is_edited_or_deleted(web):
    income_mode(web)
    laptop = goal(web)
    key, _ = got_paid(web.bot, 10000)
    web.post(f"income/{key}/split", {"free": 4000, "goals": {laptop: 1000}})
    assert web.get("home")["budget_pt"] == 400_000
    web.post(f"entries/{key}", {"amount": 8000}, method="PATCH")
    home = web.get("home")
    assert (home["budget_pt"], home["unsplit_pt"]) == (
        0,
        800_000,
    )  # the old split is void; the income waits again
    view = web.get("planner")
    assert [row["id"] for row in view["unsplit"]] == [key] and view["splits"] == []
    assert {g["id"]: g["saved_pt"] for g in view["goals"]}[laptop] == 0
    web.post(f"income/{key}/split", {"free": 3000})
    assert web.get("home")["budget_pt"] == 300_000
    assert (
        json.loads(web.store.get("allocations", key)["voided"])["free_pt"] == 400_000
    )  # the void split is recorded
    web.call("DELETE", f"/api/entries/{key}")
    assert web.get("home")["budget_pt"] == 0
    assert web.get("planner")["splits"] == []


def test_an_undone_income_no_longer_fills_the_pool(web):
    income_mode(web)
    key, _ = got_paid(web.bot, 1000)
    web.post(f"income/{key}/split", {"free": 1000})
    web.bot.say("امسح", result("undo"))
    assert web.get("home")["budget_pt"] == 0


# Income keys are per request (review finding 5)


def test_new_income_is_collected_per_request_and_never_shared(web):
    import threading

    core = web.bot.core
    income_mode(web)
    with core.collecting_income() as mine:
        other = threading.Thread(target=lambda: got_paid(web.bot, 700, note="تاني"))
        other.start()
        other.join()
        assert mine == []  # another request's income is not this request's
        key, _ = got_paid(web.bot, 500)
    assert mine == [key]
    got_paid(web.bot, 300, note="برا")  # outside any request: nothing is kept
    with core.collecting_income() as later:
        pass
    assert later == []


# The queue job: each unit of work on its own (review finding 3)


class Flaky:
    """An agent whose chat and first split fail, recording which incomes it was asked to split."""

    def __init__(self):
        self.split = []

    def chat(self, *_args, **_kwargs):
        raise RuntimeError("model down")

    def split_income(self, key, _now):
        self.split.append(key)
        if len(self.split) == 1:
            raise RuntimeError("one bad income")
        return "ok"


def test_a_failing_question_or_income_does_not_stop_the_other_incomes(world, monkeypatch):
    built = session.function_app.deps()
    agent = Flaky()
    monkeypatch.setattr(session.function_app, "deps", lambda: replace(built, agent=agent))
    job = json.dumps({"question": "صرفت كام", "income": ["a", "b", "c"]})
    session.function_app.answer_question.build().get_user_function()(
        SimpleNamespace(get_body=lambda: job.encode())
    )
    assert agent.split == ["a", "b", "c"]
