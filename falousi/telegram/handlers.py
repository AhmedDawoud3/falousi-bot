"""Telegram update routing: multi-user resolution, deep-linking, messages, reactions, callbacks."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from falousi import trace
from falousi.core import Reply
from falousi.domain import messages, policy
from falousi.telegram.client import BACKUP_DOCUMENT, BUTTON, restore_buttons

log = logging.getLogger(__name__)


def _extract_link_token(text: str | None) -> str:
    if not text or not text.startswith("/start"):
        return ""
    parts = text.strip().split(maxsplit=1)
    if len(parts) < 2:
        return ""
    arg = parts[1].strip()
    return arg[5:] if arg.startswith("link_") else ""


def _resolve_chat_actor(
    incoming_chat_id: int | None,
    owner_chat_id: int,
    core: Any,
    read_photo: Any,
    read_sms: Any,
    on_button: Any,
    users: Any = None,
    resolve_user: Any = None,
    on_user_resolved: Any = None,
) -> tuple[dict[str, Any] | None, Any, Any, Any, Any]:
    if incoming_chat_id is None:
        return None, core, read_photo, read_sms, on_button
    if users is None:
        if incoming_chat_id != owner_chat_id:
            return None, core, read_photo, read_sms, on_button
        owner = {"id": "owner", "role": "super_admin", "status": "active"}
        if on_user_resolved:
            on_user_resolved(owner)
        return owner, core, read_photo, read_sms, on_button

    user = users.by_telegram_chat(incoming_chat_id, allowed_chat_id=owner_chat_id)
    if not user:
        return None, core, read_photo, read_sms, on_button
    if on_user_resolved:
        on_user_resolved(user)
    if user.get("role") == "super_admin" or user["id"] == "owner":
        return user, core, read_photo, read_sms, on_button

    trace.redact()
    if resolve_user is None:
        return user, core, read_photo, read_sms, on_button
    rt = resolve_user(user["id"])
    rt_agent = getattr(rt, "agent", None)
    return (
        user,
        getattr(rt, "core", core),
        getattr(rt, "read_photo", read_photo),
        getattr(rt, "read_sms", read_sms),
        rt_agent.on_button if rt_agent is not None else None,
    )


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
    *,
    users: Any = None,
    resolve_user: Any = None,
    on_user_resolved: Any = None,
) -> None:
    """Process one Telegram webhook update for the owner or a linked invited user."""
    if "callback_query" in update:
        _handle_button(
            update["callback_query"],
            telegram,
            chat_id,
            on_button,
            core=core,
            now=now,
            users=users,
            resolve_user=resolve_user,
            on_user_resolved=on_user_resolved,
        )
        return
    if "message_reaction" in update:
        _handle_reaction(
            update["message_reaction"],
            core,
            telegram,
            chat_id,
            now,
            users=users,
            resolve_user=resolve_user,
            on_user_resolved=on_user_resolved,
        )
        return
    message = update.get("message")
    if not message:
        return
    incoming_chat_id = message.get("chat", {}).get("id")
    link_token = _extract_link_token(message.get("text"))
    if link_token and users is not None and isinstance(incoming_chat_id, int):
        linked = users.consume_telegram_link_token(
            link_token, incoming_chat_id, now, allowed_chat_id=chat_id
        )
        if linked:
            trace.redact()
            trace.label("telegram_link")
            if on_user_resolved:
                on_user_resolved(linked)
            telegram.call("sendMessage", chat_id=incoming_chat_id, text=messages.TELEGRAM_LINKED)
            return
        trace.outsider("bad_link")
        return

    user, u_core, u_photo, u_sms, _ = _resolve_chat_actor(
        incoming_chat_id,
        chat_id,
        core,
        read_photo,
        read_sms,
        on_button,
        users=users,
        resolve_user=resolve_user,
        on_user_resolved=on_user_resolved,
    )
    if user is None or not isinstance(incoming_chat_id, int):
        trace.outsider("other_chat")
        return
    message_id = message["message_id"]
    if not u_core.store.claim("telegram", message_id):
        return
    is_admin = user.get("role") == "super_admin"
    try:
        reply = _route(
            message,
            u_core,
            telegram,
            listen,
            now,
            on_ask,
            u_photo,
            u_sms,
            is_super_admin=is_admin,
        )
    except Exception as error:
        log.error("message %s failed: %s", message_id, type(error).__name__)
        reply = Reply(messages.FAILURE)
    if reply.document:
        telegram.send_document(incoming_chat_id, reply.filename, reply.document)
    trace.searchable(reply.text)
    if reply.text:
        extra = {"reply_markup": reply.buttons} if reply.buttons else {}
        sent = telegram.call("sendMessage", chat_id=incoming_chat_id, text=reply.text, **extra)
        if isinstance(sent, dict) and sent.get("message_id"):
            u_core.note_pending_message(sent["message_id"])
    log.info("message %s handled", message_id)


def _handle_reaction(
    reaction: dict[str, Any],
    core: Any,
    telegram: Any,
    chat_id: int,
    now: datetime,
    *,
    users: Any = None,
    resolve_user: Any = None,
    on_user_resolved: Any = None,
) -> None:
    """An emoji reaction added to a confirmation prompt confirms it as Yes."""
    incoming_chat_id = reaction.get("chat", {}).get("id")
    user, u_core, _, _, _ = _resolve_chat_actor(
        incoming_chat_id,
        chat_id,
        core,
        None,
        None,
        None,
        users=users,
        resolve_user=resolve_user,
        on_user_resolved=on_user_resolved,
    )
    if user is None or not isinstance(incoming_chat_id, int):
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
        reply = u_core.confirm_pending_reaction(message_id, now)
    except Exception as error:
        log.error("reaction %s failed: %s", message_id, type(error).__name__)
        reply = messages.FAILURE
    if reply:
        trace.searchable(reply)
        telegram.call("sendMessage", chat_id=incoming_chat_id, text=reply)
    log.info("reaction %s handled", message_id)


def _handle_button(
    query: dict[str, Any],
    telegram: Any,
    chat_id: int,
    on_button: Any,
    core: Any = None,
    now: datetime | None = None,
    *,
    users: Any = None,
    resolve_user: Any = None,
    on_user_resolved: Any = None,
) -> None:
    """Handle an inline callback button press from an allowed chat."""
    message = query.get("message") or {}
    incoming_chat_id = message.get("chat", {}).get("id")
    user, u_core, _, _, u_on_button = _resolve_chat_actor(
        incoming_chat_id,
        chat_id,
        core,
        None,
        None,
        on_button,
        users=users,
        resolve_user=resolve_user,
        on_user_resolved=on_user_resolved,
    )
    if user is None or not isinstance(incoming_chat_id, int):
        trace.outsider("other_chat")
        return
    telegram.call("answerCallbackQuery", callback_query_id=query["id"])
    pressed = BUTTON.fullmatch(query.get("data") or "")
    if not pressed:
        return
    action, target_id = pressed.groups()
    is_admin = user.get("role") == "super_admin"
    if action == "restore" and u_core and is_admin:
        reply = u_core.confirm_telegram_restore(target_id, telegram.download)
    elif action == "cancel_restore" and u_core and is_admin:
        reply = u_core.cancel_telegram_restore(target_id)
    elif action == "prop_yes" and u_core:
        reply = u_core.apply_proposal(target_id, now)
    elif action == "prop_no" and u_core:
        reply = u_core.reject_proposal(target_id)
    elif u_on_button:
        reply = u_on_button(action, target_id)
    elif action == "del" and u_core:
        reply = messages.ENTRY_DELETED if u_core.delete_entry(target_id) else messages.UNDO_NOTHING
    else:
        return
    telegram.call(
        "editMessageReplyMarkup",
        chat_id=incoming_chat_id,
        message_id=message["message_id"],
        reply_markup={"inline_keyboard": []},
    )
    if reply:
        telegram.call("sendMessage", chat_id=incoming_chat_id, text=reply)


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
    *,
    is_super_admin: bool = True,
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
        if not is_super_admin:
            return Reply(messages.RESTORE_ADMIN_ONLY)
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
