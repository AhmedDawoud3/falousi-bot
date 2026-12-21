"""Pydantic validation schemas and JSON view serializers for HTTP API responses."""

from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, field_validator

from falousi import trace
from falousi.domain import dates, policy

DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
TRACE_SOURCES = ("telegram", "web", "email", "job", "sms")
TRACE_STATUSES = ("ok", "error", "outsider")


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
    category_id: str = ""
    category_source: str = ""
    price_source: str = ""

    @field_validator("id", "unit", "category_id", "category_source", "price_source", mode="before")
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


def _decode_json_list(raw: Any) -> list[Any]:
    if not raw:
        return []
    try:
        data = json.loads(raw) if isinstance(raw, str) else raw
        return data if isinstance(data, list) else []
    except ValueError:
        return []


def _decode_json_dict(raw: Any) -> dict[str, Any] | None:
    if not raw:
        return None
    try:
        data = json.loads(raw) if isinstance(raw, str) else raw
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
        "raw_note": row.get("raw_note", ""),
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
        "enrich_trace": row.get("enrich_trace", ""),
        "memory_rule_id": row.get("memory_rule_id", ""),
        "memory_source": row.get("memory_source", ""),
        "memory_reason": row.get("memory_reason", ""),
        "memory_fields": _decode_json_list(row.get("memory_fields")),
        "memory_confidence": float(row.get("memory_confidence") or 0.0),
        "memory_suggestion": _decode_json_dict(row.get("memory_suggestion")),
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
    view["merchant_id"] = row.get("merchant_id", "")
    if receipt:
        view["receipt"] = receipt
    return view
