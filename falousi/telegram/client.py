"""Telegram Bot API client and inline keyboard builders."""

from __future__ import annotations

import os
import re
import time
from typing import Any

import httpx

from falousi.domain import messages
from falousi.runtime import net

BUTTON = re.compile(r"(undo|del|keep|restore|cancel_restore|prop_yes|prop_no):([\w-]{1,40})")
BACKUP_DOCUMENT = re.compile(r"^falousi-backup-.*\.json(\.gz)?$", re.IGNORECASE)


class Telegram:
    """Thin Telegram Bot API client."""

    def __init__(self, token: str | None = None, http: Any = None) -> None:
        resolved = token or os.environ["TELEGRAM_BOT_TOKEN"]
        self.base = f"https://api.telegram.org/bot{resolved}"
        self.files = f"https://api.telegram.org/file/bot{resolved}"
        self.http = http or httpx.Client()

    def call(self, method: str, **params: Any) -> Any:
        """Invoke a Telegram Bot API JSON method."""
        response = net.with_retry(
            lambda: self.http.post(f"{self.base}/{method}", json=params, timeout=40)
        )
        return response.json()["result"]

    def download(self, file_id: str) -> bytes:
        """Fetch file bytes for a Telegram file_id."""
        info = self.call("getFile", file_id=file_id)
        for _ in range(2):
            if "file_path" in info:
                break
            time.sleep(net.RETRY_SECONDS)
            info = self.call("getFile", file_id=file_id)
        path = info["file_path"]
        return net.with_retry(lambda: self.http.get(f"{self.files}/{path}", timeout=40)).content

    def send_document(self, chat_id: int, filename: str, data: bytes) -> None:
        """Upload a binary document attachment to Telegram."""
        net.with_retry(
            lambda: self.http.post(
                f"{self.base}/sendDocument",
                data={"chat_id": chat_id},
                files={"document": (filename, data)},
                timeout=40,
            )
        )


def proposal_buttons(proposal_id: str) -> dict[str, Any]:
    """Return approve/reject inline buttons for an agent proposal."""
    return messages.proposal_buttons(proposal_id)


def restore_buttons(token: str) -> dict[str, Any]:
    """Return confirm/cancel buttons for a Telegram backup restore prompt."""
    return {
        "inline_keyboard": [
            [
                {"text": messages.RESTORE_CONFIRM_BUTTON, "callback_data": f"restore:{token}"},
                {
                    "text": messages.RESTORE_CANCEL_BUTTON,
                    "callback_data": f"cancel_restore:{token}",
                },
            ]
        ]
    }


def undo_button(run_id: str) -> dict[str, Any]:
    """An inline Undo button reverting all changes of `run_id`."""
    return {
        "inline_keyboard": [[{"text": messages.UNDO_BUTTON, "callback_data": f"undo:{run_id}"}]]
    }


def duplicate_buttons(row_key: str) -> dict[str, Any]:
    """Inline buttons under a duplicate alert: delete the new entry, or keep it."""
    return {
        "inline_keyboard": [
            [
                {"text": messages.DELETE_BUTTON, "callback_data": f"del:{row_key}"},
                {"text": messages.KEEP_BUTTON, "callback_data": f"keep:{row_key}"},
            ]
        ]
    }
