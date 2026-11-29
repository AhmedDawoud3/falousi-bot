"""Shared HTTP constants, scalar validators, and WebApi typing host."""

from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from falousi.api.views import (
    DAY,
    TRACE_SOURCES,
    TRACE_STATUSES,
    Invalid,
    ReceiptLineInput,
    ReceiptPatch,
    _parse_receipt,
    entry_view,
    logged_cairo,
    trace_filters,
    trace_view,
)
from falousi.domain import dates, policy
from falousi.domain.money import to_pt

_DEFAULT_DIST = Path(__file__).resolve().parent.parent.parent / "web" / "dist"
GZIP_EXTS = frozenset(
    {".html", ".js", ".mjs", ".css", ".svg", ".json", ".webmanifest", ".txt", ".map"}
)
DASHBOARD_CACHE_MAX = 64
CLAIM_TTL_MINUTES = 10
MAX_AUDIO_BYTES = 10_000_000
HISTORY_MONTHS = 12
RECENT_ENTRIES = 8
SPLITS_SHOWN = 10
TRACE_PAGE = 50
TRACE_SNIPPET = 240
SPENDING_KINDS = ("free", "fixed", "goal")
CATEGORY_KINDS = (*SPENDING_KINDS, "refund")
FORM_KINDS = (*SPENDING_KINDS, "refund", "income", "transfer", "to_person", "from_person")
IMPORT_KINDS = ("free", "refund", "income", "transfer")
IMPORT_SOURCES = {"file": "import", "sms": "sms"}
IMPORT_ID = re.compile(r"[0-9a-f]{12}")
_CLERK_ORIGINS = "https://*.clerk.accounts.dev https://*.clerk.com https://*.protect.clerk.com"
_TURNSTILE = "https://challenges.cloudflare.com"
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        f"default-src 'self'; script-src 'self' {_CLERK_ORIGINS} {_TURNSTILE}; "
        f"worker-src 'self' blob:; style-src 'self' 'unsafe-inline' {_CLERK_ORIGINS}; "
        f"connect-src 'self' {_CLERK_ORIGINS} {_TURNSTILE}; "
        f"img-src 'self' data: blob: https://img.clerk.com https://*.clerk.com; "
        f"font-src 'self' https://*.clerk.com; "
        f"frame-src 'self' {_TURNSTILE} {_CLERK_ORIGINS}; "
        "frame-ancestors 'none'; base-uri 'none'"
    ),
    # Not no-referrer: that sends "Origin: null" on form posts, which fails origin check.
    "Referrer-Policy": "same-origin",
    "X-Content-Type-Options": "nosniff",
}

EVAL_INTENTS = (
    "add",
    "income",
    "transfer",
    "person",
    "balance_check",
    "trade",
    "correct_last",
    "undo",
    "remaining",
    "ask",
    "request",
    "unknown",
)
DASHBOARD_WINDOWS = (3, 6, 12, 24)
DASHBOARD_LIMITS = (5, 8, 10, 20)
DASHBOARD_PREF_KEYS = ("version", "filters", "chartModes", "widgets", "kpis", "activePreset")
MAX_PREFS_CHARS = 16_000


def dist_dir() -> Path:
    """Resolve static build directory dynamically so tests can patch falousi.api.DIST."""
    mod = sys.modules.get("falousi.api")
    val = getattr(mod, "DIST", None) if mod is not None else None
    return val if isinstance(val, Path) else _DEFAULT_DIST


@dataclass
class Response:
    status: int = 200
    body: bytes = b""
    headers: dict[str, str] = field(default_factory=dict)
    content_type: str = ""


def _json(data: Any, status: int = 200) -> Response:
    return Response(
        status,
        json.dumps(data, ensure_ascii=False).encode(),
        content_type="application/json; charset=utf-8",
    )


def _undo(turn: dict[str, Any]) -> dict[str, Any]:
    """The undo link for a chat run that changed entries."""
    return (
        {"undo": {"run_id": turn["run_id"], "changes": turn["changes"]}}
        if turn.get("changes")
        else {}
    )


def _empty(status: int) -> Response:
    return Response(status)


def _pt(value: Any, name: str = "amount", minimum: int = 1) -> int:
    try:
        pt = to_pt(value)
    except Exception as error:
        raise Invalid(name) from error
    if pt < minimum or pt > policy.MAX_STORED_PT:
        raise Invalid(name)
    return pt


def _month(value: Any) -> str:
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", value or ""):
        raise Invalid("month")
    return str(value)


def _date(value: Any) -> str:
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value or ""):
        raise Invalid("date")
    return str(value)


def _time(value: Any) -> str:
    valid = dates.normalize_time(value)
    if not valid:
        raise Invalid("time")
    return valid


def _entry_sort_key(row: dict[str, Any]) -> tuple[str, str, str]:
    created = row.get("created_utc", "")
    when = row.get("time") or (dates.local_time(created) if created else "")
    return (row.get("date", ""), when, created)


def _text(value: Any, name: str, limit: int = 80, required: bool = False) -> str:
    if not isinstance(value, str) or (required and not value.strip()):
        raise Invalid(name)
    return value.strip()[:limit]


class _ApiHost:
    """Shared typing base for WebApi route mixins."""

    read_mapping: Any
    inbound_sms_secret: str
    root_store: Any
    users: Any
    friends: Any
    notify_user: Any
    clerk_client: Any
    clerk_jwt_key: str
    clerk_publishable_key: str
    bot_username: str
    super_admin_email: str
    allowed_chat_id: int | None
    secret: str
    base_url: str
    listen: Any
    inbound_secret: str
    read_email: Any
    translate: Any
    traces: Any
    _static_cache: dict[Any, tuple[bytes, bytes | None]]
    _dashboard_cache: dict[Any, bytes]
    _dashboard_cache_version: int

    @property
    def current_user(self) -> dict[str, Any]:
        return {}

    @property
    def core(self) -> Any:
        return None

    @core.setter
    def core(self, value: Any) -> None:
        pass

    @property
    def store(self) -> Any:
        return None

    @property
    def agent(self) -> Any:
        return None

    @agent.setter
    def agent(self, value: Any) -> None:
        pass

    @property
    def read_screenshot(self) -> Any:
        return None

    @read_screenshot.setter
    def read_screenshot(self, value: Any) -> None:
        pass

    @property
    def read_sms(self) -> Any:
        return None

    @read_sms.setter
    def read_sms(self, value: Any) -> None:
        pass

    @property
    def suggest_budget(self) -> Any:
        return None

    @suggest_budget.setter
    def suggest_budget(self, value: Any) -> None:
        pass

    @property
    def notify(self) -> Any:
        return None

    @notify.setter
    def notify(self, value: Any) -> None:
        pass

    if TYPE_CHECKING:

        def __getattr__(self, name: str) -> Any: ...


__all__ = [
    "CATEGORY_KINDS",
    "CLAIM_TTL_MINUTES",
    "DASHBOARD_CACHE_MAX",
    "DASHBOARD_LIMITS",
    "DASHBOARD_PREF_KEYS",
    "DASHBOARD_WINDOWS",
    "DAY",
    "EVAL_INTENTS",
    "FORM_KINDS",
    "GZIP_EXTS",
    "HISTORY_MONTHS",
    "IMPORT_ID",
    "IMPORT_KINDS",
    "IMPORT_SOURCES",
    "MAX_AUDIO_BYTES",
    "MAX_PREFS_CHARS",
    "RECENT_ENTRIES",
    "SECURITY_HEADERS",
    "SPENDING_KINDS",
    "SPLITS_SHOWN",
    "TRACE_PAGE",
    "TRACE_SNIPPET",
    "TRACE_SOURCES",
    "TRACE_STATUSES",
    "_DEFAULT_DIST",
    "Invalid",
    "ReceiptLineInput",
    "ReceiptPatch",
    "Response",
    "_ApiHost",
    "_date",
    "_empty",
    "_entry_sort_key",
    "_json",
    "_month",
    "_parse_receipt",
    "_pt",
    "_text",
    "_time",
    "_undo",
    "dist_dir",
    "entry_view",
    "logged_cairo",
    "trace_filters",
    "trace_view",
]
