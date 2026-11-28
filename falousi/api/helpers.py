"""Shared HTTP response helpers, validation schemas, and trace/entry formatters."""

from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, Field, field_validator

from falousi import trace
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
TRACE_SOURCES = ("telegram", "web", "email", "job")
TRACE_STATUSES = ("ok", "error", "outsider")
DAY = re.compile(r"\d{4}-\d{2}-\d{2}")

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


class Invalid(Exception):
    """A request the owner should correct. The message is ours, never raw exception details."""


class ReceiptLineInput(BaseModel):
    id: str = ""
    name: str = ""
    original: str = ""
    item_key: str = ""
    qty: float = Field(default=1, gt=0)
    unit: str = ""
    unit_pt: int | None = Field(default=None, ge=0)
    category: str = ""
    category_source: str = ""
    price_source: str = ""

    @field_validator("id", "unit", "category_source", "price_source", mode="before")
    @classmethod
    def clip_short(cls, value: Any) -> str:
        return (value or "").strip()[:40] if isinstance(value, str) else ""

    @field_validator("name", "item_key", "category", mode="before")
    @classmethod
    def clip_medium(cls, value: Any) -> str:
        return (value or "").strip()[:80] if isinstance(value, str) else ""

    @field_validator("original", mode="before")
    @classmethod
    def clip_long(cls, value: Any) -> str:
        return (value or "").strip()[:120] if isinstance(value, str) else ""


class ReceiptPatch(BaseModel):
    merchant: str = ""
    store_type: str = ""
    time: str = ""
    payment: str = ""
    source: str = ""
    lines: list[ReceiptLineInput] = Field(default_factory=list, max_length=100)
    vat_pt: int = Field(default=0, ge=0)
    service_pt: int = Field(default=0, ge=0)
    delivery_pt: int = Field(default=0, ge=0)
    discount_pt: int = Field(default=0, ge=0)
    stated_total_pt: int | None = Field(default=None, ge=0)
    sync_amount: bool = True

    @field_validator("merchant", mode="before")
    @classmethod
    def clip_merchant(cls, value: Any) -> str:
        return (value or "").strip()[:80] if isinstance(value, str) else ""

    @field_validator("store_type", "payment", "source", mode="before")
    @classmethod
    def clip_meta(cls, value: Any) -> str:
        return (value or "").strip()[:40] if isinstance(value, str) else ""

    @field_validator("time", mode="before")
    @classmethod
    def clip_time(cls, value: Any) -> str:
        text = (value or "").strip()[:16] if isinstance(value, str) else ""
        if not text:
            return ""
        norm = dates.normalize_time(text)
        if not norm:
            raise ValueError("invalid time")
        return norm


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


def trace_view(row: dict[str, Any], snippet: int | None = None) -> dict[str, Any]:
    """Serialize a trace index row for API responses."""
    keys = ("source", "name", "status", "reason", "parent", "errors", "models", "created_utc")
    return {"id": row["RowKey"], **{key: row.get(key, "") for key in keys}} | {
        "ms": row.get("ms", 0),
        "usd": row.get("usd", 0.0),
        "steps": row.get("steps", 0),
        "media": row.get("media", 0),
        "text": row.get("text", "")[:snippet],
        "flags": [name for name in row.get("flags", "").split(",") if name],
        "note": row.get("note", ""),
    }


def trace_filters(query: dict[str, Any]) -> tuple[list[str], Any]:
    """Build validated OData clauses and a Python filter predicate for trace queries."""
    where: list[str] = []
    source = query.get("source", "")
    status = query.get("status", "")
    flag = query.get("flag", "")
    if source:
        if source not in TRACE_SOURCES:
            raise Invalid("source")
        where.append(f"source eq '{source}'")
    if status:
        if status not in TRACE_STATUSES:
            raise Invalid("status")
        where.append(f"status eq '{status}'")
    if flag:
        if flag != "any" and flag not in trace.FLAGS:
            raise Invalid("flag")
        where.append("flagged eq true")
    for key, bound in (("from", "ge '{}'"), ("to", "lt '{}~'")):
        day = query.get(key, "")
        if day:
            if not DAY.fullmatch(day):
                raise Invalid(key)
            where.append("created_utc " + bound.format(day))
    if query.get("min_usd"):
        try:
            where.append(f"usd ge {float(query['min_usd'])}")
        except ValueError as error:
            raise Invalid("min_usd") from error
    words = query.get("q", "").strip().lower()
    model = query.get("model", "").strip()

    def keep(row: dict[str, Any]) -> bool:
        if words and words not in (row.get("text", "") + " " + row.get("name", "")).lower():
            return False
        if model and model not in row.get("models", "").split(","):
            return False
        return flag in ("", "any") or flag in row.get("flags", "").split(",")

    return where, keep


def logged_cairo(created_utc: str) -> str:
    """Format creation timestamp in Africa/Cairo time as 'YYYY-MM-DD HH:MM'."""
    if not created_utc:
        return ""
    dt = datetime.fromisoformat(created_utc)
    return f"{dates.local_date(dt)} {dates.local_time(created_utc)}"


def _parse_receipt(raw: Any) -> dict[str, Any] | None:
    if not raw:
        return None
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else None
    except ValueError:
        return None


def entry_view(row: dict[str, Any], names: dict[str, str] | None = None) -> dict[str, Any]:
    """Serialize a transaction row into its web API representation."""
    names = names or {}
    logged = logged_cairo(row.get("created_utc", ""))
    view: dict[str, Any] = {
        "id": row["RowKey"],
        "date": row["date"],
        "time": row.get("time") or (logged.split(" ")[1] if " " in logged else ""),
        "logged": logged,
        "amount_pt": row["amount_pt"],
        "my_share_pt": policy.my_share(row),
        "kind": row["kind"],
        "category": row.get("category", ""),
        "category_id": row.get("category_id", ""),
        "category_source": row.get("category_source", ""),
        "category_confidence": float(row.get("category_confidence") or 0.0),
        "category_reason": row.get("category_reason", ""),
        "category_rule_id": row.get("category_rule_id", ""),
        "category_needs_review": bool(row.get("category_needs_review", False)),
        "note": row.get("note", ""),
        "account": row.get("account", ""),
        "to_account": row.get("to_account", ""),
        "goal_id": row.get("goal_id", ""),
        "refund_of": row.get("refund_of", ""),
        "reimbursed_by": row.get("reimbursed_by", ""),
        "reimbursed_of": row.get("reimbursed_of", ""),
        "source": row.get("source", ""),
        "import_id": row.get("import_id", ""),
        "estimated": row.get("estimated", False),
        "sms_matched": bool(row.get("sms_matched")),
        "sms_text": row.get("raw_text", "") if row.get("source") == "sms" else "",
        "trace": row.get("trace", ""),
        "shares": [
            {
                "person": share["person"],
                "name": names.get(share["person"], share["person"]),
                "pt": share["pt"],
            }
            for share in policy.shares_of(row)
        ],
    }
    receipt = _parse_receipt(row.get("receipt"))
    merchant = row.get("merchant") or ((receipt or {}).get("merchant", ""))
    view["merchant"] = merchant
    view["merchant_key"] = row.get("merchant_key") or (
        policy.merchant_key(merchant) if merchant else ""
    )
    if receipt:
        view["receipt"] = receipt
    return view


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
