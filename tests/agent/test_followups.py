"""Follow-ups the agent books for itself: limits, run once when due by the hourly tick, undo and the web list."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from helpers import NOW, Bot
from test_agent import Model, chat_api, tool_results

from falousi import followups
from falousi.agent import Agent
from falousi.domain import dates

TASK = "Check whether the 500 refund from the shop was logged"
SATURDAY_9 = datetime(2026, 10, 17, 6, 0, tzinfo=UTC)  # 09:00 in Cairo


@pytest.fixture
def setup(store):
    bot = Bot(store)

    def make(*turns, **kwargs):
        model = Model(*turns)
        return Agent(bot.core, model, "parse", [].append, **kwargs), model

    return SimpleNamespace(bot=bot, make=make, store=store)


def book(date="2026-10-17", hour=10, task=TASK):
    return ("FollowUp", {"date": date, "hour": hour, "task": task})


def quiet_jobs(store, now):
    """The daily, weekly and monthly jobs already ran, so a tick only has follow-ups to do."""
    local = now.astimezone(dates.TZ)
    week = (local.date() - timedelta(days=local.weekday())).isoformat()
    store.merge(
        "state",
        "agent-state",
        {
            "last_daily": local.date().isoformat(),
            "last_weekly": week,
            "last_monthly": local.strftime("%Y-%m"),
            "entries_since": str(dates.epoch_ms(now)),
        },
    )


def test_a_booked_check_in_runs_once_when_its_hour_comes(setup):
    agent, model = setup.make([book()], "هفكرك يوم السبت", "the refund is not logged yet")
    agent.chat("فكرني السبت لو الفلوس رجعت", NOW)
    [waiting] = followups.waiting(setup.store)
    assert (waiting["due_date"], waiting["hour"], waiting["task"]) == ("2026-10-17", 10, TASK)
    quiet_jobs(setup.store, SATURDAY_9)
    assert agent.tick(SATURDAY_9) == []  # 09:00, booked for 10:00
    ten = SATURDAY_9 + timedelta(hours=1)
    assert agent.tick(ten) == ["followup"]
    assert TASK in model.calls[-1]["input"][0]["content"]
    assert "SendMessage" in {tool["name"] for tool in model.calls[-1]["tools"]}
    assert agent.tick(ten + timedelta(hours=1)) == []
    assert not followups.waiting(setup.store)


def test_bookings_stay_within_the_limits(setup):
    today = NOW.astimezone(dates.TZ).date()
    asks = [
        book(date=(today - timedelta(days=1)).isoformat()),
        book(date=(today + timedelta(days=followups.MAX_DAYS + 1)).isoformat()),
        book(date="next friday"),
        book(hour=24),
        *[
            book(date=(today + timedelta(days=n + 1)).isoformat())
            for n in range(followups.MAX_PENDING + 1)
        ],
    ]
    agent, model = setup.make(asks, "تمام", max_steps=30)
    agent.run("daily", "job", NOW, max_steps=30)
    results = tool_results(model)
    assert [row.get("error", "")[:12] for row in results[:4]] == [
        "The date mus",
        "The date mus",
        "The date mus",
        "The hour mus",
    ]
    assert all(row.get("ok") for row in results[4 : 4 + followups.MAX_PENDING])
    assert results[-1]["error"].startswith(
        f"{followups.MAX_PENDING} follow-ups are already waiting"
    )
    assert len(followups.waiting(setup.store)) == followups.MAX_PENDING


def test_undoing_the_run_that_booked_it_cancels_it(setup):
    agent, _ = setup.make([book()], "تمام")
    agent.run("daily", "job", NOW)
    run_id = setup.store.rows("agentruns")[0]["RowKey"]
    assert followups.waiting(setup.store)
    agent.undo_run(run_id)
    assert not followups.waiting(setup.store)


def test_the_owner_sees_and_cancels_check_ins_on_the_web(setup):
    agent, model = setup.make(
        [book()],
        "تمام",
        [("CancelFollowUp", {"id": "nope"}), ("CancelFollowUp", {"id": "a/b#c"})],
        "تمام",
    )
    agent.run("daily", "job", NOW)
    call = chat_api(agent, setup.bot.core)
    [shown] = call("GET", "followups")["followups"]
    assert (shown["date"], shown["hour"], shown["task"]) == ("2026-10-17", 10, TASK)
    call("DELETE", f"followups/{shown['id']}")
    assert call("GET", "followups") == {"followups": []}
    agent.run("daily", "job", NOW)
    assert tool_results(model) == [
        {"error": "No such waiting follow-up."},
        {"error": "Invalid arguments."},
    ]
