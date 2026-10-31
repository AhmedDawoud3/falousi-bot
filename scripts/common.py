"""Shared helpers for spike and eval scripts. Never print a secret value."""

import json
import logging
import os
import sys
from pathlib import Path

import httpx
import openai

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

SECRET_NAMES = (
    "TELEGRAM_BOT_TOKEN",
    "TELEGRAM_WEBHOOK_SECRET",
    "WEB_SESSION_SECRET",
    "INBOUND_EMAIL_SECRET",
    "FOUNDRY_API_KEY",
)
EVAL_DATA = {
    "categories": ["قهوة", "أكل", "مواصلات", "بنزين", "بيت وفواتير"],
    "goals": [],
    "accounts": ["كاش", "بنك", "ثاندر"],
}
AMOUNT_TOLERANCE = 0.001


def load_settings(*required):
    """Load local.settings.json into the environment without showing it."""
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    values = json.loads((ROOT / "local.settings.json").read_text(encoding="utf-8-sig"))["Values"]
    os.environ.update({name: str(value) for name, value in values.items()})
    missing = [name for name in required if not os.environ.get(name)]
    if missing:
        sys.exit(f"Missing settings: {', '.join(missing)}")
    # httpx logs full URLs at INFO, and Telegram URLs contain the bot token.
    for name in ("httpx", "httpcore", "openai"):
        logging.getLogger(name).setLevel(logging.WARNING)


def scrub(text):
    for name in SECRET_NAMES:
        value = os.environ.get(name)
        if value:
            text = text.replace(value, "***")
    return text


def describe_error(error):
    """Class and status only, plus the API's own message, with secrets removed."""
    status = getattr(error, "status_code", None) or getattr(getattr(error, "response", None), "status_code", None)
    detail = error.message if isinstance(error, openai.APIStatusError) else ""
    return scrub(f"{type(error).__name__} status={status} {detail}".strip())


def run(main):
    """Run a script so an uncaught error can't print a URL containing the token."""
    try:
        main()
    except Exception as error:  # noqa: BLE001
        sys.exit(describe_error(error))


def foundry_client():
    return openai.OpenAI(
        base_url=os.environ["FOUNDRY_BASE_URL"], api_key=os.environ["FOUNDRY_API_KEY"], max_retries=1
    )


def served_model(client, deployment):
    """Ask which model really answers. A reused deployment name keeps serving the old model for a while."""
    reply = client.chat.completions.create(model=deployment, messages=[{"role": "user", "content": "Reply with OK"}])
    return reply.model


def load_jsonl(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def check(parsed, expected):
    """Return the fields that are wrong; empty means pass. Note and category don't count."""
    failures = []
    if parsed.intent != expected["intent"]:
        failures.append("intent")
    got = sorted(item.amount for item in parsed.items)
    want = sorted(expected.get("amounts", []))
    if len(got) != len(want) or any(abs(a - b) > AMOUNT_TOLERANCE for a, b in zip(got, want)):
        failures.append("amounts")
    if parsed.date_offset_days != expected.get("date_offset_days", 0):
        failures.append("date")
    if expected.get("low_confidence") and parsed.confidence != "low":
        failures.append("confidence")
    if "kind" in expected and any(item.kind != expected["kind"] for item in parsed.items):
        failures.append("kind")
    for field in ("side", "quantity", "price"):
        if field in expected and getattr(parsed.trade, field, None) != expected[field]:
            failures.append(field)
    return failures


class Telegram:
    def __init__(self):
        self.base = f"https://api.telegram.org/bot{os.environ['TELEGRAM_BOT_TOKEN']}"
        self.files = f"https://api.telegram.org/file/bot{os.environ['TELEGRAM_BOT_TOKEN']}"
        self.http = httpx.Client(timeout=40)

    def call(self, method, **params):
        response = self.http.post(f"{self.base}/{method}", json=params)
        response.raise_for_status()
        return response.json()["result"]

    def download(self, file_id):
        path = self.call("getFile", file_id=file_id)["file_path"]
        response = self.http.get(f"{self.files}/{path}", timeout=10)
        response.raise_for_status()
        return response.content
