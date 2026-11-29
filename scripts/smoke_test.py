"""End-to-end check of the deployed app (TEST_PLAN section E). Live: costs cents and messages the owner's chat.

It removes every entry it creates. Prints status and timing only.
Usage: python scripts/smoke_test.py https://<host>
"""

import os
import sys
import time
from datetime import UTC, datetime

import httpx
from common import ROOT, load_settings, run
from configure_app import storage_account

from falousi.api.auth import session_cookie
from falousi.storage.store import connect
from falousi.telegram import Telegram

DONE_MESSAGE = "ده كان اختبار بعد الرفع، ومسحت اللي اتسجل فيه."
SECRET_HEADER = "X-Telegram-Bot-Api-Secret-Token"
QUESTION_SECONDS = 120


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    load_settings(
        "TELEGRAM_BOT_TOKEN", "TELEGRAM_WEBHOOK_SECRET", "ALLOWED_CHAT_ID", "WEB_SESSION_SECRET"
    )
    base = sys.argv[1].rstrip("/")
    webhook = f"{base}/api/telegram"
    chat_id = int(os.environ["ALLOWED_CHAT_ID"])
    secret = os.environ["TELEGRAM_WEBHOOK_SECRET"]
    http = httpx.Client(timeout=120)
    telegram = Telegram()
    os.environ["TABLES_ACCOUNT_URL"] = f"https://{storage_account()}.table.core.windows.net"
    os.environ.pop("TABLES_CONNECTION", None)  # the deployed app's storage, not local Azurite
    store = connect()
    next_id = int(time.time())
    created = []

    def post(message, header=secret, chat=chat_id, message_id=None):
        nonlocal next_id
        if message_id is None:
            next_id += 1
            message_id = next_id
            created.append(message_id)
        body = {
            "update_id": message_id,
            "message": {"message_id": message_id, "chat": {"id": chat}} | message,
        }
        started = time.perf_counter()
        response = http.post(webhook, json=body, headers={SECRET_HEADER: header})
        return response, time.perf_counter() - started, message_id

    def rows(message_id):
        return store.rows("transactions", f"message_id eq '{message_id}'")

    def check(name, passed, detail=""):
        print(f"{'pass' if passed else 'FAIL'}  {name} {detail}".rstrip())

    check("health", http.get(f"{base}/api/health").status_code == 200)

    info = telegram.call("getWebhookInfo")
    check("webhook url", info["url"] == webhook)
    check("webhook one connection", info.get("max_connections") == 1)
    check("webhook no error", not info.get("last_error_message"))

    response, seconds, wrong_id = post({"text": "قهوة بخمسين"}, header="wrong")
    check(
        "wrong secret: empty 200, nothing saved",
        response.status_code == 200
        and not response.content
        and not rows(wrong_id)
        and not store.get("state", f"msg-telegram-{wrong_id}"),
    )

    response, seconds, other_id = post({"text": "قهوة بخمسين"}, chat=chat_id + 1)
    check(
        "other chat: empty 200, nothing saved",
        response.status_code == 200
        and not response.content
        and not rows(other_id)
        and not store.get("state", f"msg-telegram-{other_id}"),
    )

    response, seconds, _ = post({"text": "/month"})
    check("command", response.status_code == 200, f"{seconds:.2f}s")

    response, seconds, _ = post({"text": "فاضل كام"})
    check("text through the real parser", response.status_code == 200, f"{seconds:.2f}s")

    audio = (ROOT / "tests" / "audio" / "01.ogg").read_bytes()
    sent = http.post(
        f"{telegram.base}/sendVoice",
        data={"chat_id": chat_id, "caption": "اختبار"},
        files={"voice": ("note.ogg", audio)},
    )
    sent.raise_for_status()
    file_id = sent.json()["result"]["voice"]["file_id"]

    voice = {"voice": {"file_id": file_id, "duration": 3}}
    response, seconds, voice_id = post(voice)
    saved = rows(voice_id)
    check(
        "real voice note saved one row",
        response.status_code == 200 and len(saved) == 1,
        f"{seconds:.2f}s",
    )
    check("amount is right", bool(saved) and saved[0]["amount_pt"] == 5000)

    post(voice, message_id=voice_id)
    check("replay adds no row", len(rows(voice_id)) == 1)

    answer = http.get(base)
    check("web app loads", answer.status_code == 200 and "root" in answer.text)
    check(
        "security headers",
        "default-src 'self'" in answer.headers.get("content-security-policy", ""),
    )
    answer = http.get(f"{base}/api/home")
    check("API without a session: empty 401", answer.status_code == 401 and not answer.content)
    check("login page asks for a password", 'type="password"' in http.get(f"{base}/login").text)
    answer = http.post(
        f"{base}/login", data={"password": "x"}, headers={"Origin": "https://evil.example"}
    )
    check("login from another site is refused", answer.status_code == 403)
    answer = http.post(
        f"{base}/api/inbound/thndr", json={"id": "x"}, headers={"X-Inbound-Secret": "wrong"}
    )
    check("forged email: empty 200", answer.status_code == 200 and not answer.content)

    # A wrong password here would count toward your lockout, and the script doesn't know the right one.
    # So it signs its own session with the secret from local.settings.json. Password checks are in tests/test_web.py.
    cookie = session_cookie(os.environ["WEB_SESSION_SECRET"], datetime.now(UTC))
    session = {"Cookie": cookie.split(";")[0]}
    answer = http.get(f"{base}/api/home", headers=session)
    check("signed in, home loads", answer.status_code == 200 and "remaining_pt" in answer.json())
    for route in ("planner", "dashboard", "investments", "people", "settings", "inbox", "entries"):
        check(
            f"signed in, {route} loads",
            http.get(f"{base}/api/{route}", headers=session).status_code == 200,
        )
    answer = http.post(f"{base}/api/entries", json={"amount": 1}, headers=session)
    check("a write without Origin is refused", answer.status_code == 403)

    runs_before = len(store.rows("agentruns"))
    post({"text": "صرفت كام على القهوة الشهر ده؟"})
    deadline = time.monotonic() + QUESTION_SECONDS
    while time.monotonic() < deadline and len(store.rows("agentruns")) == runs_before:
        time.sleep(3)
    runs = store.rows("agentruns")
    check(
        "a question goes through the queue to the agent",
        len(runs) > runs_before and runs[0]["status"] == "done",
    )

    for message_id in created:
        for row in rows(message_id):
            store.delete("transactions", row["RowKey"])
        if store.get("state", f"msg-telegram-{message_id}"):
            store.delete("state", f"msg-telegram-{message_id}")
    telegram.call("sendMessage", chat_id=chat_id, text=DONE_MESSAGE)
    check("test entries removed", not rows(voice_id))


if __name__ == "__main__":
    run(main)
