"""Telegram update routing: messages, voice notes, photos, reactions, and callbacks."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from falousi import trace
from falousi.core import Reply
from falousi.domain import messages, policy
from falousi.telegram.client import BACKUP_DOCUMENT, BUTTON, restore_buttons

log = logging.getLogger(__name__)


def handle_update(
    update: dict[str, Any],
    core: Any,
    telegram: Any,
    listen: Any,
    chat_id: int,
    now: datetime,
    on_ask: Any = None,
    read_photo: Any = None,
    read_sms: Any = None,
    on_button: Any = None,
) -> None:
    """Process one Telegram webhook update from the allowed owner chat."""
    if "callback_query" in update:
        _handle_button(update["callback_query"], telegram, chat_id, on_button, core=core, now=now)
        return
    if "message_reaction" in update:
        _handle_reaction(update["message_reaction"], core, telegram, chat_id, now)
        return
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
    except Exception as error:
        log.error("message %s failed: %s", message_id, type(error).__name__)
        reply = Reply(messages.FAILURE)
    if reply.document:
        telegram.send_document(chat_id, reply.filename, reply.document)
    trace.searchable(reply.text)
    if reply.text:
        extra = {"reply_markup": reply.buttons} if reply.buttons else {}
        sent = telegram.call("sendMessage", chat_id=chat_id, text=reply.text, **extra)
        if isinstance(sent, dict) and sent.get("message_id"):
            core.note_pending_message(sent["message_id"])
    log.info("message %s handled", message_id)


def _handle_reaction(
    reaction: dict[str, Any], core: Any, telegram: Any, chat_id: int, now: datetime
) -> None:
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
    except Exception as error:
        log.error("reaction %s failed: %s", message_id, type(error).__name__)
        reply = messages.FAILURE
    if reply:
        trace.searchable(reply)
        telegram.call("sendMessage", chat_id=chat_id, text=reply)
    log.info("reaction %s handled", message_id)


def _handle_button(
    query: dict[str, Any],
    telegram: Any,
    chat_id: int,
    on_button: Any,
    core: Any = None,
    now: datetime | None = None,
) -> None:
    """Handle an inline callback button press from the allowed chat."""
    message = query.get("message") or {}
    if message.get("chat", {}).get("id") != chat_id:
        trace.outsider("other_chat")
        return
    telegram.call("answerCallbackQuery", callback_query_id=query["id"])
    pressed = BUTTON.fullmatch(query.get("data") or "")
    if not pressed:
        return
    action, target_id = pressed.groups()
    if action == "restore" and core:
        reply = core.confirm_telegram_restore(target_id, telegram.download)
    elif action == "cancel_restore" and core:
        reply = core.cancel_telegram_restore(target_id)
    elif action == "prop_yes" and core:
        reply = core.apply_proposal(target_id, now)
    elif action == "prop_no" and core:
        reply = core.reject_proposal(target_id)
    elif on_button:
        reply = on_button(action, target_id)
    elif action == "del" and core:
        reply = messages.ENTRY_DELETED if core.delete_entry(target_id) else messages.UNDO_NOTHING
    else:
        return
    telegram.call(
        "editMessageReplyMarkup",
        chat_id=chat_id,
        message_id=message["message_id"],
        reply_markup={"inline_keyboard": []},
    )
    if reply:
        telegram.call("sendMessage", chat_id=chat_id, text=reply)


def _merchant_reply(text: str, saved: list[dict[str, Any]]) -> Reply:
    buttons = None
    if saved and text.startswith("سجلت "):
        buttons = {
            "inline_keyboard": [
                [{"text": messages.UNDO_BUTTON, "callback_data": f"del:{saved[0]['RowKey']}"}]
            ]
        }
    return Reply(text, buttons=buttons)


def _route(
    message: dict[str, Any],
    core: Any,
    telegram: Any,
    listen: Any,
    now: datetime,
    on_ask: Any,
    read_photo: Any,
    read_sms: Any = None,
) -> Reply:
    message_id = message["message_id"]
    text = message.get("text")
    if text:
        trace.searchable(text)
        if text.startswith("/"):
            trace.label("command")
            return core.command(text, now)
        forwarded = "forward_origin" in message or "forward_date" in message
        if read_sms and (forwarded or policy.looks_like_sms(text)):
            trace.label("sms")
            result = read_sms(text)
            if result.kind != "unknown" and (forwarded or result.kind != "not_bank"):
                return Reply(core.handle_sms(result, text, "telegram", message_id, now))
        trace.label("text")
        with core.collecting_saved() as saved:
            reply = core.handle_text(text, "text", "telegram", message_id, now, on_ask)
        return _merchant_reply(reply, saved)
    photos = message.get("photo")
    if photos and read_photo:
        trace.label("screenshot")
        largest = max(photos, key=lambda photo: photo.get("file_size", 0))
        result = read_photo(telegram.download(largest["file_id"]), "image/jpeg")
        with core.collecting_saved() as saved:
            reply = core.handle_screenshot(result, "telegram", message_id, now)
        caption = (message.get("caption") or "").strip()
        if caption and on_ask and result.doc_type == "receipt":
            trace.searchable(caption)
            reply = messages.join(reply, on_ask(caption))
        return _merchant_reply(reply, saved)
    document = message.get("document")
    file_name = (document.get("file_name") or "").strip() if document else ""
    if document and BACKUP_DOCUMENT.fullmatch(file_name):
        trace.label("backup_restore")
        if not core.is_empty_for_restore():
            return Reply(messages.RESTORE_NOT_EMPTY)
        raw = telegram.download(document["file_id"])
        token, resp_text = core.prepare_telegram_restore(document["file_id"], raw, now)
        return Reply(text=resp_text, buttons=restore_buttons(token) if token else None)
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
    with core.collecting_saved() as saved:
        reply = core.handle_text(transcript, "voice", "telegram", message_id, now, on_ask)
    return _merchant_reply(reply, saved)
