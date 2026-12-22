"""Web port: lazy package facade keeping static fast-path free of heavy imports."""

from __future__ import annotations

from importlib import import_module
from typing import TYPE_CHECKING, Any

from falousi.api.static_files import _DEFAULT_DIST

DIST = _DEFAULT_DIST

if TYPE_CHECKING:
    from falousi.api.helpers import (
        CATEGORY_KINDS,
        CLAIM_TTL_MINUTES,
        DASHBOARD_CACHE_MAX,
        DASHBOARD_LIMITS,
        DASHBOARD_PREF_KEYS,
        DASHBOARD_WINDOWS,
        DAY,
        EVAL_INTENTS,
        FORM_KINDS,
        GZIP_EXTS,
        HISTORY_MONTHS,
        IMPORT_ID,
        IMPORT_KINDS,
        IMPORT_SOURCES,
        MAX_AUDIO_BYTES,
        MAX_PREFS_CHARS,
        RECENT_ENTRIES,
        SECURITY_HEADERS,
        SPLITS_SHOWN,
        TRACE_PAGE,
        TRACE_SNIPPET,
        TRACE_SOURCES,
        TRACE_STATUSES,
        Invalid,
        ReceiptLineInput,
        ReceiptPatch,
        Response,
        _date,
        _empty,
        _entry_sort_key,
        _json,
        _month,
        _pt,
        _text,
        _time,
        _undo,
        entry_view,
        logged_cairo,
        trace_filters,
        trace_view,
    )
    from falousi.api.router import WebApi

_HELPER_EXPORTS = frozenset(
    {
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
        "SPLITS_SHOWN",
        "TRACE_PAGE",
        "TRACE_SNIPPET",
        "TRACE_SOURCES",
        "TRACE_STATUSES",
        "Invalid",
        "ReceiptLineInput",
        "ReceiptPatch",
        "Response",
        "_date",
        "_empty",
        "_entry_sort_key",
        "_json",
        "_month",
        "_pt",
        "_text",
        "_time",
        "_undo",
        "entry_view",
        "logged_cairo",
        "trace_filters",
        "trace_view",
    }
)


def __getattr__(name: str) -> Any:
    if name == "WebApi":
        return import_module("falousi.api.router").WebApi
    if name in _HELPER_EXPORTS:
        return getattr(import_module("falousi.api.helpers"), name)
    raise AttributeError(f"module 'falousi.api' has no attribute {name!r}")


__all__ = [
    "CATEGORY_KINDS",
    "CLAIM_TTL_MINUTES",
    "DASHBOARD_CACHE_MAX",
    "DASHBOARD_LIMITS",
    "DASHBOARD_PREF_KEYS",
    "DASHBOARD_WINDOWS",
    "DAY",
    "DIST",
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
    "SPLITS_SHOWN",
    "TRACE_PAGE",
    "TRACE_SNIPPET",
    "TRACE_SOURCES",
    "TRACE_STATUSES",
    "Invalid",
    "ReceiptLineInput",
    "ReceiptPatch",
    "Response",
    "WebApi",
    "_date",
    "_empty",
    "_entry_sort_key",
    "_json",
    "_month",
    "_pt",
    "_text",
    "_time",
    "_undo",
    "entry_view",
    "logged_cairo",
    "trace_filters",
    "trace_view",
]
