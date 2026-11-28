"""Real Foundry and Telegram calls, costs cents: .venv/Scripts/python.exe -m pytest -m live"""

import os
from datetime import timedelta

import pytest
from common import EVAL_DATA, ROOT, check, foundry_client, load_jsonl, load_settings
from eval_parser import SAFETY_IDS, TARGET
from helpers import NOW, Bot
from test_receipts import dinner

from falousi.agent import Agent
from falousi.capture.parser import parse_text
from falousi.domain import policy
from falousi.telegram import Telegram

pytestmark = pytest.mark.live


def test_parser_meets_the_gate():
    load_settings("FOUNDRY_BASE_URL", "FOUNDRY_API_KEY", "PARSE_DEPLOYMENT")
    client = foundry_client()
    rows = load_jsonl(ROOT / "tests" / "fixtures" / "phrases.jsonl")
    failed = [
        row["id"]
        for row in rows
        if check(parse_text(client, os.environ["PARSE_DEPLOYMENT"], row["text"], **EVAL_DATA), row)
    ]
    assert 1 - len(failed) / len(rows) >= TARGET, failed
    assert not SAFETY_IDS & set(failed), failed


def test_telegram_token_works():
    load_settings("TELEGRAM_BOT_TOKEN")
    assert Telegram().call("getMe")["is_bot"]


SPLITS = [
    # (what the owner says, my part, Omar's balance with me after)
    ("عمر عليه البرجر وحولهم إنستاباي", 89600, 0),
    ("عمر اللي دفع الفاتورة كلها، وأنا عليا البيتزا والسلطة بس", 89600, -89600),
    ("قسمناها بالنص أنا وعمر وهيبعتلي نصيبه بكرة", 64000, 64000),
]


@pytest.mark.parametrize("said, mine, omar", SPLITS)
def test_the_agent_splits_a_receipt_the_way_the_owner_says(store, said, mine, omar):
    """The real model picks the method and the people; code does the math. The receipt is the one in test_receipts."""
    load_settings("FOUNDRY_BASE_URL", "FOUNDRY_API_KEY", "PARSE_DEPLOYMENT")
    bot = Bot(store)
    row = dinner(bot)
    deployment = (
        os.environ.get("ANALYSIS_DEPLOYMENT") or os.environ["PARSE_DEPLOYMENT"]
    )  # the same model in production
    agent = Agent(bot.core, foundry_client(), deployment, [].append)
    agent.chat(said, NOW + timedelta(minutes=2), source="telegram")
    entry = next(item for item in bot.saved() if item["RowKey"] == row["RowKey"])
    assert entry["my_share_pt"] == mine
    assert policy.person_balances(bot.saved()).get(policy.normalize("عمر"), 0) == omar
