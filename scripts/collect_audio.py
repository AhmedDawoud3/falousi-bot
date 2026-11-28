"""Collect the test voice notes through Telegram, checking each as it arrives (TEST_PLAN section A).

The bot tells the owner what to say next and what it heard. Send /redo to record the last one again.
Run again to resume: existing files are kept. Use --redo 4 16 to delete those notes and record only them.
Stops when all are recorded or after 45 idle minutes.
"""

import argparse
import os
import sys
import time

from common import (
    EVAL_DATA,
    ROOT,
    check,
    describe_error,
    foundry_client,
    load_jsonl,
    load_settings,
    run,
)

from falousi.capture.parser import parse_text
from falousi.capture.transcribe import transcribe
from falousi.telegram import Telegram

AUDIO_DIR = ROOT / "tests" / "audio"
IDLE_LIMIT_SECONDS = 45 * 60


def audio_path(number):
    return AUDIO_DIR / f"{number:02}.ogg"


def first_missing(total):
    return next((n for n in range(1, total + 1) if not audio_path(n).exists()), total + 1)


def try_note(client, http, audio, label):
    """Return the verdict line for the bot's reply, surviving any API failure."""
    try:
        started = time.perf_counter()
        heard = transcribe(
            http, os.environ["FOUNDRY_BASE_URL"], os.environ["FOUNDRY_API_KEY"], audio
        )
        transcribed = time.perf_counter()
        parsed = parse_text(client, os.environ["PARSE_DEPLOYMENT"], heard, **EVAL_DATA)
        finished = time.perf_counter()
    except Exception as error:
        print(f"note {label['id']:>2}: {describe_error(error)}")
        return f"حصلت مشكلة: {type(error).__name__}"
    failures = check(parsed, label)
    print(
        f"note {label['id']:>2}: {failures if failures else 'pass'} "
        f"stt={transcribed - started:.2f}s parse={finished - transcribed:.2f}s"
    )
    mark = "✓" if not failures else "✗"
    return f"{mark} سمعت: «{heard}»\n{finished - started:.1f} ثانية"


def main():
    arguments = argparse.ArgumentParser()
    arguments.add_argument(
        "--redo", type=int, nargs="*", default=[], help="note numbers to delete and record again"
    )
    options = arguments.parse_args()

    load_settings(
        "TELEGRAM_BOT_TOKEN",
        "ALLOWED_CHAT_ID",
        "FOUNDRY_BASE_URL",
        "FOUNDRY_API_KEY",
        "PARSE_DEPLOYMENT",
    )
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    labels = load_jsonl(ROOT / "tests" / "fixtures" / "voice_labels.jsonl")
    total = len(labels)
    client = foundry_client()
    telegram = Telegram()
    chat = int(os.environ["ALLOWED_CHAT_ID"])

    if telegram.call("getWebhookInfo")["url"]:
        sys.exit("A webhook is set, so getUpdates can't run. Delete it first.")
    print(f"bot: @{telegram.call('getMe')['username']}")

    def say(text):
        telegram.call("sendMessage", chat_id=chat, text=text)

    def next_prompt(number):
        return f"{number}/{total} قول: «{labels[number - 1]['say']}»"

    old = telegram.call("getUpdates", offset=-1, timeout=0)
    offset = old[-1]["update_id"] + 1 if old else None

    for redo in options.redo:
        audio_path(redo).unlink(missing_ok=True)
    number = first_missing(total)
    previous = None
    if number > total:
        print("all notes already recorded")
        return
    say("هسجل الرسايل الصوتية للاختبار. لو غلطت ابعت /redo.\n\n" + next_prompt(number))
    print(f"waiting for note {number}/{total}")

    last_activity = time.monotonic()
    while number <= total:
        if time.monotonic() - last_activity > IDLE_LIMIT_SECONDS:
            print(f"idle limit reached, {number - 1}/{total} recorded; run again to resume")
            return
        for update in telegram.call(
            "getUpdates", offset=offset, timeout=30, allowed_updates=["message"]
        ):
            offset = update["update_id"] + 1
            message = update.get("message") or {}
            if message.get("chat", {}).get("id") != chat:
                continue
            last_activity = time.monotonic()
            if message.get("text") == "/redo" and previous:
                audio_path(previous).unlink(missing_ok=True)
                previous = None
                number = first_missing(total)
                say(next_prompt(number))
            elif "voice" in message and number <= total:
                audio = telegram.download(message["voice"]["file_id"])
                audio_path(number).write_bytes(audio)
                verdict = try_note(client, telegram.http, audio, labels[number - 1])
                previous = number
                number = first_missing(total)
                say(f"{verdict}\n\n{next_prompt(number) if number <= total else 'خلصنا، شكراً.'}")
    print(f"done: {total}/{total} recorded")


if __name__ == "__main__":
    run(main)
