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
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data: blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    ),
    # Not no-referrer: that sends "Origin: null" on form posts, which fails origin check.
    "Referrer-Policy": "same-origin",
    "X-Content-Type-Options": "nosniff",
}
LOGIN_PAGE = (
    '<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8">\n'
    '<meta name="viewport" content="width=device-width,initial-scale=1"><title>فلوسي</title>\n'
    '<link rel="stylesheet" href="/login.css"></head><body><main>\n'
    '<div class="brand"><span class="dot"></span><span>FALOUSI LEDGER</span></div>'
    '<h1>فلوسي</h1><p class="sub">دفتر المصاريف والثروة الشخصي</p>'
    '<p class="msg">{message}</p>{form}</main></body></html>'
)
LOGIN_FORM = (
    '<form method="post" action="/login"><label for="password">كلمة السر</label>\n'
    '<input id="password" type="password" name="password" '
    'autocomplete="current-password" required autofocus>\n'
    '<button type="submit">دخول</button></form>'
)
LOGIN_WRONG = "كلمة السر غلط."
LOGIN_LOCKED = "محاولات كتير غلط. جرّب تاني بعد 15 دقيقة."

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

    core: Any
    read_sms: Any
    read_mapping: Any
    suggest_budget: Any
    inbound_sms_secret: str
    store: Any
    secret: str
    base_url: str
    listen: Any
    agent: Any
    inbound_secret: str
    read_email: Any
    read_screenshot: Any
    notify: Any
    password_hash: str
    translate: Any
    traces: Any
    _static_cache: dict[Any, tuple[bytes, bytes | None]]
    _dashboard_cache: dict[Any, bytes]
    _dashboard_cache_version: int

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
    "LOGIN_FORM",
    "LOGIN_LOCKED",
    "LOGIN_PAGE",
    "LOGIN_WRONG",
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
