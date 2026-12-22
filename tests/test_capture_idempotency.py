"""Slice 23: Web capture idempotency, draft persistence, and voice retry."""

import re
from datetime import timedelta
from pathlib import Path

from helpers import NOW, add
from test_web import web  # noqa: F401

ROOT = Path(__file__).resolve().parent.parent


def test_repeated_message_id_returns_cached_reply_and_undo_within_10_min(web):  # noqa: F811
    web.bot.scripted = add(50)
    first = web.post("message", {"id": "m-idem-1", "text": "قهوة بخمسين"}, at=NOW)
    assert first["reply"].startswith("تمام. 50 ج")
    assert first["undo"]["run_id"]
    assert first["entry"]["amount_pt"] == 5_000
    calls_after_first = web.bot.model_calls

    repeat = web.post(
        "message", {"id": "m-idem-1", "text": "قهوة بخمسين"}, at=NOW + timedelta(minutes=9)
    )
    assert repeat == first
    assert web.bot.model_calls == calls_after_first
    assert len(web.bot.saved()) == 1

    expired = web.post(
        "message", {"id": "m-idem-1", "text": "قهوة بخمسين"}, at=NOW + timedelta(minutes=11)
    )
    assert expired == {"reply": ""}
    assert len(web.bot.saved()) == 1


def test_repeated_message_question_returns_cached_question_and_choices(web):  # noqa: F811
    web.bot.scripted = add(1500, "تذكرة", confidence="low")
    first = web.post("message", {"id": "m-q-1", "text": "تذكرة ١٥٠٠"}, at=NOW)
    assert "صح" in first["reply"]
    assert first.get("question")

    repeat = web.post(
        "message", {"id": "m-q-1", "text": "تذكرة ١٥٠٠"}, at=NOW + timedelta(minutes=2)
    )
    assert repeat == first


def test_repeated_voice_id_returns_cached_reply_heard_and_undo(web):  # noqa: F811
    web.bot.scripted = add(50)
    listen_calls = []
    orig_listen = web.api.listen

    def counting_listen(body, content_type):
        listen_calls.append(content_type)
        return orig_listen(body, content_type)

    web.api.listen = counting_listen
    headers = {"x-message-id": "v-idem-1", "x-seconds": "3", "content-type": "audio/webm"}
    first = web.post("voice", raw=b"audio", headers=headers, at=NOW)
    assert first["heard"] == "قهوة بخمسين"
    assert first["undo"]["run_id"]
    assert len(listen_calls) == 1
    assert len(web.bot.saved()) == 1

    repeat = web.post("voice", raw=b"audio", headers=headers, at=NOW + timedelta(minutes=5))
    assert repeat == first
    assert len(listen_calls) == 1
    assert len(web.bot.saved()) == 1


def test_repeated_screenshot_id_returns_cached_reply(web):  # noqa: F811
    from falousi import readers

    calls = []
    web.api.read_screenshot = lambda body, media_type="image/jpeg": (
        calls.append(media_type),
        readers.ScreenshotResult(
            doc_type="balance",
            account="ثاندر",
            balance=12_000.0,
            receipt_amount=None,
            holdings=[],
            confidence="high",
        ),
    )[1]
    headers = {"x-message-id": "s-idem-1", "content-type": "image/jpeg"}
    first = web.post("screenshot", raw=b"imgbytes", headers=headers, at=NOW)
    assert first["reply"]
    assert len(calls) == 1

    repeat = web.post("screenshot", raw=b"imgbytes", headers=headers, at=NOW + timedelta(minutes=4))
    assert repeat == first
    assert len(calls) == 1


def test_quick_capture_and_api_implement_draft_reuse_localstorage_and_voice_retry():
    api_js = (ROOT / "web" / "src" / "api" / "api.ts").read_text(encoding="utf-8")
    qc_js = (ROOT / "web" / "src" / "app" / "QuickCapture.tsx").read_text(encoding="utf-8")
    i18n_js = (ROOT / "web" / "src" / "i18n" / "en.ts").read_text(encoding="utf-8")

    # sendAudio accepts caller-supplied draft message id
    assert re.search(
        r"export async function sendAudio\(\s*blob\b[^)]*seconds\b[^)]*messageId\b",
        api_js,
    )

    # QuickCapture persists ONLY text drafts in localStorage (with try/catch) and clears on success
    assert "falousi.captureDraft" in qc_js
    assert "localStorage" in qc_js
    assert "try" in qc_js and "catch" in qc_js

    # Failed voice keeps recording in memory with same id and Retry button (never written to localStorage)
    assert "failedVoice" in qc_js
    assert "retryVoice" in qc_js or "handleRetryVoice" in qc_js
    assert "voiceNotSent" in i18n_js and "Didn't send." in i18n_js
    assert "localStorage" not in qc_js.split("failedVoice")[1].split("\n")[0]
