"""Shared helpers for spike and eval scripts. Never print a secret value."""

import json
import os
import sys
from pathlib import Path

import openai

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from falousi.runtime.net import quiet_http_logs

SECRET_NAMES = (
    "TELEGRAM_BOT_TOKEN",
    "TELEGRAM_WEBHOOK_SECRET",
    "CLERK_SECRET_KEY",
    "WEB_SESSION_SECRET",
    "INBOUND_EMAIL_SECRET",
    "INBOUND_SMS_SECRET",
    "FOUNDRY_API_KEY",
)
EVAL_DATA = {
    "categories": ["قهوة", "أكل", "مواصلات", "بنزين", "بيت وفواتير"],
    "goals": [],
    "accounts": ["كاش", "بنك", "ثاندر"],
    "people": ["أحمد", "ماما"],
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
    quiet_http_logs()


def scrub(text):
    for name in SECRET_NAMES:
        value = os.environ.get(name)
        if value:
            text = text.replace(value, "***")
    return text


def describe_error(error):
    """Class and status only, plus the API's own message, with secrets removed."""
    status = getattr(error, "status_code", None) or getattr(
        getattr(error, "response", None), "status_code", None
    )
    detail = error.message if isinstance(error, openai.APIStatusError) else ""
    return scrub(f"{type(error).__name__} status={status} {detail}".strip())


def run(main):
    """Run a script so an uncaught error can't print a URL containing the token."""
    try:
        main()
    except Exception as error:
        sys.exit(describe_error(error))


def foundry_client():
    return openai.OpenAI(
        base_url=os.environ["FOUNDRY_BASE_URL"],
        api_key=os.environ["FOUNDRY_API_KEY"],
        max_retries=1,
    )


def served_model(client, deployment):
    """Ask which model really answers. A reused deployment name keeps serving the old model for a while."""
    reply = client.chat.completions.create(
        model=deployment, messages=[{"role": "user", "content": "Reply with OK"}]
    )
    return reply.model


PRIVATE_EVALS = ROOT / "private" / "evals"


def private_cases():
    """Cases saved from real traces by scripts/pull_evals.py. Real data: callers print pass or fail per field only."""
    path = PRIVATE_EVALS / "cases.jsonl"
    if not path.exists():
        sys.exit("No private cases. Run scripts/pull_evals.py first.")
    return load_jsonl(path)


def private_line(case_id, failures):
    """One result line for a real case: its id and the failing field names, never a value."""
    return f"{case_id} {'pass' if not failures else 'FAIL ' + ','.join(failures)}"


def load_jsonl(path):
    return [
        json.loads(line)
        for line in Path(path).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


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
    if "time" in expected and parsed.time != expected["time"]:
        failures.append("time")
    if expected.get("low_confidence") and parsed.confidence != "low":
        failures.append("confidence")
    if "kind" in expected and any(item.kind != expected["kind"] for item in parsed.items):
        failures.append("kind")
    for field in ("side", "quantity", "price"):
        if field in expected and getattr(parsed.trade, field, None) != expected[field]:
            failures.append(field)
    if "kinds" in expected and sorted(item.kind for item in parsed.items) != sorted(
        expected["kinds"]
    ):
        failures.append("kinds")
    if "others" in expected:
        got_others = sorted(
            [other.amount, other.paid] for item in parsed.items for other in item.others
        )
        if got_others != sorted(expected["others"]):
            failures.append("others")
    if "paid_by" in expected and not any(
        expected["paid_by"] in (item.paid_by or "") for item in parsed.items
    ):
        failures.append("paid_by")
    if "person" in expected and not any(
        expected["person"] in (item.person or "") for item in parsed.items
    ):
        failures.append("person")
    return failures


def note_misses(parsed, expected):
    """Reported, not scored: expected words missing from the notes."""
    notes = " ".join(item.note for item in parsed.items)
    return [word for word in expected.get("note_hint", []) if word not in notes]
