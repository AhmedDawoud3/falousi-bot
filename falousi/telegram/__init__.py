"""Telegram port: turns updates into core calls. Never log a URL or exception message."""

from __future__ import annotations

from falousi.telegram.client import (
    BACKUP_DOCUMENT,
    BUTTON,
    Telegram,
    duplicate_buttons,
    proposal_buttons,
    restore_buttons,
    undo_button,
)
from falousi.telegram.handlers import (
    _handle_button,
    _handle_reaction,
    _merchant_reply,
    _route,
    handle_update,
)

__all__ = [
    "BACKUP_DOCUMENT",
    "BUTTON",
    "Telegram",
    "_handle_button",
    "_handle_reaction",
    "_merchant_reply",
    "_route",
    "duplicate_buttons",
    "handle_update",
    "proposal_buttons",
    "restore_buttons",
    "undo_button",
]
