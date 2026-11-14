"""Telegram port: turns updates into core calls. Never log a URL or an exception message here,
because Telegram URLs contain the bot token."""

import logging
import os
import re

import httpx

from falousi import messages, policy, trace
from falousi.core import Reply
from falousi.net import with_retry

log = logging.getLogger(__name__)


class Telegram:
    def __init__(self, token=None, http=None):
        token = token or os.environ["TELEGRAM_BOT_TOKEN"]
        self.base = f"https://api.telegram.org/bot{token}"
        self.files = f"https://api.telegram.org/file/bot{token}"
        self.http = http or httpx.Client()

    def call(self, method, **params):
        response = with_retry(lambda: self.http.post(f"{self.base}/{method}", json=params, timeout=40))
        return response.json()["result"]

    def download(self, file_id):
        path = self.call("getFile", file_id=file_id)["file_path"]
        return with_retry(lambda: self.http.get(f"{self.files}/{path}", timeout=10)).content

    def send_document(self, chat_id, filename, data):
        with_retry(
            lambda: self.http.post(
                f"{self.base}/sendDocument", data={"chat_id": chat_id}, files={"document": (filename, data)}, timeout=40
            )
        )


BUTTON = re.compile(r"(undo|del|keep):([\w-]{1,40})")


def undo_button(run_id):
    """An inline Undo under a chat reply that changed entries; pressing it reverts that whole run."""
    return {"inline_keyboard": [[{"text": messages.UNDO_BUTTON, "callback_data": f"undo:{run_id}"}]]}


def duplicate_buttons(row_key):
    """Under an alert about a likely duplicate: delete the new entry, or keep it."""
    return {"inline_keyboard": [[
        {"text": messages.DELETE_BUTTON, "callback_data": f"del:{row_key}"},
        {"text": messages.KEEP_BUTTON, "callback_data": f"keep:{row_key}"},
    ]]}


def handle_update(update, core, telegram, listen, chat_id, now, on_ask=None, read_photo=None, read_sms=None, on_button=None):
    """`listen` turns audio into a transcript. Other chats and repeats are ignored without a word."""
    if "callback_query" in update:
        return _handle_button(update["callback_query"], telegram, chat_id, on_button)
    if "message_reaction" in update:
        return _handle_reaction(update["message_reaction"], core, telegram, chat_id, now)
    message = update.get("message")
    if not message or message.get("chat", {}).get("id") != chat_id:
        if message:
            trace.outsider("other_chat")
        return
    message_id = message["message_id"]
    if not core.store.claim("telegram", message_id):
        return
    try:
        reply = _route(message, core, telegram, listen, now, on_ask, read_photo, read_sms)
    except Exception as error:  # noqa: BLE001
        log.error("message %s failed: %s", message_id, type(error).__name__)
        reply = Reply(messages.FAILURE)
    if reply.document:
        telegram.send_document(chat_id, reply.filename, reply.document)
    trace.searchable(reply.text)
    if reply.text:
        sent = telegram.call("sendMessage", chat_id=chat_id, text=reply.text)
        if isinstance(sent, dict) and sent.get("message_id"):
            core.note_pending_message(sent["message_id"])
    log.info("message %s handled", message_id)


def _handle_reaction(reaction, core, telegram, chat_id, now):
    """An emoji reaction added to a confirmation prompt confirms it as Yes."""
    if reaction.get("chat", {}).get("id") != chat_id:
        trace.outsider("other_chat")
        return
    old_reaction = reaction.get("old_reaction") or []
    new_reaction = reaction.get("new_reaction") or []
    if not any(item not in old_reaction for item in new_reaction):
        return
    message_id = reaction.get("message_id")
    if not message_id:
        return
    trace.label("reaction")
    try:
        reply = core.confirm_pending_reaction(message_id, now)
    except Exception as error:  # noqa: BLE001
        log.error("reaction %s failed: %s", message_id, type(error).__name__)
        reply = messages.FAILURE
    if reply:
        trace.searchable(reply)
        telegram.call("sendMessage", chat_id=chat_id, text=reply)
    log.info("reaction %s handled", message_id)


def _handle_button(query, telegram, chat_id, on_button):
    """A pressed button (Undo, Delete, Keep). A press from another chat, or with data we did not send, is ignored.
    `on_button(action, id)` does it and returns the reply, or "" for none."""
    message = query.get("message") or {}
    if message.get("chat", {}).get("id") != chat_id:
        trace.outsider("other_chat")
        return
    telegram.call("answerCallbackQuery", callback_query_id=query["id"])
    pressed = BUTTON.fullmatch(query.get("data") or "")
    if not on_button or not pressed:
        return
    reply = on_button(*pressed.groups())
    telegram.call("editMessageReplyMarkup", chat_id=chat_id, message_id=message["message_id"], reply_markup={"inline_keyboard": []})
    if reply:
        telegram.call("sendMessage", chat_id=chat_id, text=reply)


def _route(message, core, telegram, listen, now, on_ask, read_photo, read_sms=None):
    message_id = message["message_id"]
    text = message.get("text")
    if text:
        trace.searchable(text)
        if text.startswith("/"):
            trace.label("command")
            return core.command(text, now)
        # Bot API 7 sends forward_origin; forward_date is the field older updates used.
        forwarded = "forward_origin" in message or "forward_date" in message
        if read_sms and (forwarded or policy.looks_like_sms(text)):
            trace.label("sms")
            result = read_sms(text)
            # A reader failure is not a verdict: the parser gets the text, as for one that is not from a bank.
            if result.kind != "unknown" and (forwarded or result.kind != "not_bank"):
                return Reply(core.handle_sms(result, text, "telegram", message_id, now))
        trace.label("text")
        return Reply(core.handle_text(text, "text", "telegram", message_id, now, on_ask))
    photos = message.get("photo")
    if photos and read_photo:
        trace.label("screenshot")
        largest = max(photos, key=lambda photo: photo.get("file_size", 0))
        result = read_photo(telegram.download(largest["file_id"]), "image/jpeg")
        reply = core.handle_screenshot(result, "telegram", message_id, now)
        caption = (message.get("caption") or "").strip()
        if caption and on_ask and result.doc_type == "receipt":
            trace.searchable(caption)
            # The caption says who paid or shared it; the chat reads it with the receipt just saved in view.
            reply = messages.join(reply, on_ask(caption))
        return Reply(reply)
    voice = message.get("voice")
    if not voice:
        return Reply(messages.HELP)
    trace.label("voice")
    refusal = core.voice_refusal(voice.get("duration", 0), now)
    if refusal:
        return Reply(refusal)
    transcript = listen(telegram.download(voice["file_id"])).strip()
    if not transcript:
        return Reply(messages.FAILURE)
    return Reply(core.handle_text(transcript, "voice", "telegram", message_id, now, on_ask))
