"""Real Foundry and Telegram calls, costs cents: .venv/Scripts/python.exe -m pytest -m live"""

import os

import pytest
from common import EVAL_DATA, ROOT, check, foundry_client, load_jsonl, load_settings
from eval_parser import SAFETY_IDS, TARGET

from falousi.parser import parse_text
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
