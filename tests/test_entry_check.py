"""The check on each new entry: code flags it first (likely duplicate, unusual amount), and only then the agent writes
one short alert, sent a few seconds after the logging reply, with Delete and Keep for a duplicate."""

from datetime import datetime, timedelta

from falousi.domain import policy
from falousi.domain.money import to_pt

AT = "2026-10-15T12:00:00+00:00"


def row(key, amount, note="غدا", at=AT, kind="free", minutes=0):
    created = (datetime.fromisoformat(at) + timedelta(minutes=minutes)).isoformat()
    return {
        "RowKey": key,
        "amount_pt": to_pt(amount),
        "my_share_pt": to_pt(amount),
        "note": note,
        "kind": kind,
        "created_utc": created,
    }


def test_the_same_amount_and_note_minutes_apart_is_a_likely_duplicate():
    new = row("b", 350, minutes=2)
    flags = policy.entry_flags(new, [row("a", 350), new], [])
    assert flags == [{"kind": "duplicate", "of": "a"}]


def test_a_different_amount_note_or_a_later_time_is_no_duplicate():
    new = row("b", 350, minutes=2)
    assert policy.entry_flags(new, [row("a", 351)], []) == []
    assert policy.entry_flags(new, [row("a", 350, note="عشا")], []) == []
    assert policy.entry_flags(new, [row("a", 350, minutes=-40)], []) == []
    assert policy.entry_flags(row("a", 350), [new], []) == []  # the earlier one is the original
    assert policy.entry_flags(new, [row("a", 350, note="غدآ!")], []) == [
        {"kind": "duplicate", "of": "a"}
    ]  # spelling


def test_three_times_the_usual_for_that_note_is_unusual():
    history = [
        row(str(n), amount, minutes=-1000 * (n + 1)) for n, amount in enumerate((100, 120, 110, 90))
    ]
    assert policy.entry_flags(row("n", 330), history, history) == [
        {"kind": "unusual", "usual_pt": to_pt(105)}
    ]
    assert policy.entry_flags(row("n", 300), history, history) == []
    assert (
        policy.entry_flags(row("n", 330), history[:2], history[:2]) == []
    )  # too little history to judge


# The agent's side: only flagged entries cost a model call


import pytest
from helpers import NOW, Bot, add
from test_agent import Model

from falousi import agent as agent_module
from falousi.agent import Agent


@pytest.fixture
def alerts(store):
    bot = Bot(store)
    sent = []

    def make(*turns):
        model = Model(*turns)
        return Agent(
            bot.core, model, "parse", lambda text, buttons=None: sent.append((text, buttons))
        ), model

    return bot, sent, make


def log_two_lunches(bot):
    with bot.core.collecting_spending() as spending:
        bot.say("غدا", add(350, note="غدا"))
        bot.say("غدا", add(350, note="غدا"))
    return spending


def test_a_likely_duplicate_gets_one_alert_with_delete_and_keep(alerts):
    bot, sent, make = alerts
    spending = log_two_lunches(bot)
    assert len(spending) == 2
    agent, model = make("شكلك سجلت الغدا مرتين. أمسح التانية؟")
    assert agent.check_entries(spending, NOW) == [spending[1]]
    assert "likely a duplicate of 350 ج «غدا»" in model.calls[0]["input"][0]["content"]
    assert {tool["name"] for tool in model.calls[0]["tools"]} == {
        tool.__name__ for tool in agent_module.READ_TOOLS
    }
    [(text, buttons)] = sent
    assert text == "شكلك سجلت الغدا مرتين. أمسح التانية؟"
    assert [button["callback_data"] for button in buttons["inline_keyboard"][0]] == [
        f"del:{spending[1]}",
        f"keep:{spending[1]}",
    ]
    assert agent.on_button("keep", spending[1]) == "" and len(bot.saved()) == 2
    assert agent.on_button("del", spending[1]) == "مسحتها." and len(bot.saved()) == 1


def test_an_entry_with_nothing_off_costs_no_model_call(alerts):
    bot, sent, make = alerts
    with bot.core.collecting_spending() as spending:
        bot.say("غدا", add(350, note="غدا"))
    agent, model = make("x")
    assert agent.check_entries(spending, NOW) == []
    assert not model.calls and not sent


def test_alerts_stop_at_the_daily_limit(alerts):
    bot, sent, make = alerts
    spending = []
    for n in range(agent_module.ALERTS_PER_DAY + 1):
        with bot.core.collecting_spending() as pair:
            bot.say("x", add(10 + n, note=f"بند {n}"))
            bot.say("x", add(10 + n, note=f"بند {n}"))
        spending.append(pair[1])
    agent, _ = make(*["تنبيه"] * 10)
    assert len(agent.check_entries(spending, NOW)) == agent_module.ALERTS_PER_DAY
    assert len(sent) == agent_module.ALERTS_PER_DAY
