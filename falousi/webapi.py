"""Web port: JSON API, login pages and static files. Every rule stays in the core and planner (SPEC section 12)."""

import gzip
import hmac
import json
import mimetypes
import re
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, unquote
from uuid import uuid4

from azure.core.exceptions import ResourceNotFoundError
from pydantic import BaseModel, Field, ValidationError, field_validator

from falousi import (
    auth,
    dates,
    imports,
    investments,
    messages,
    planner,
    policy,
    proposals,
    trace,
    usage,
)
from falousi import store as store_mod
from falousi.money import fmt, to_pt

DIST = Path(__file__).resolve().parent.parent / "web" / "dist"
GZIP_EXTS = frozenset({".html", ".js", ".mjs", ".css", ".svg", ".json", ".webmanifest", ".txt", ".map"})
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
        "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    ),
    # Not no-referrer: that makes browsers send "Origin: null" on form posts, which the login's origin check refuses.
    "Referrer-Policy": "same-origin",
    "X-Content-Type-Options": "nosniff",
}
LOGIN_PAGE = """<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>فلوسي</title>
<link rel="stylesheet" href="/login.css"></head><body><main>
<div class="brand"><span class="dot"></span><span>FALOUSI LEDGER</span></div><h1>فلوسي</h1><p class="sub">دفتر المصاريف والثروة الشخصي</p><p class="msg">{message}</p>{form}</main></body></html>"""
LOGIN_FORM = """<form method="post" action="/login"><label for="password">كلمة السر</label>
<input id="password" type="password" name="password" autocomplete="current-password" required autofocus>
<button type="submit">دخول</button></form>"""
LOGIN_WRONG = "كلمة السر غلط."
LOGIN_LOCKED = "محاولات كتير غلط. جرّب تاني بعد 15 دقيقة."


@dataclass
class Response:
    status: int = 200
    body: bytes = b""
    headers: dict = field(default_factory=dict)
    content_type: str = ""


def _json(data, status=200):
    return Response(status, json.dumps(data, ensure_ascii=False).encode(), content_type="application/json; charset=utf-8")


def _undo(turn):
    """The undo link for a chat run that changed entries."""
    return {"undo": {"run_id": turn["run_id"], "changes": turn["changes"]}} if turn.get("changes") else {}


def _empty(status):
    return Response(status)


class Invalid(Exception):
    """A request the owner should correct. The message is one of ours, never from an exception."""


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
    def clip_short(cls, value):
        return (value or "").strip()[:40] if isinstance(value, str) else ""

    @field_validator("name", "item_key", "category", mode="before")
    @classmethod
    def clip_medium(cls, value):
        return (value or "").strip()[:80] if isinstance(value, str) else ""

    @field_validator("original", mode="before")
    @classmethod
    def clip_long(cls, value):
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
    def clip_merchant(cls, value):
        return (value or "").strip()[:80] if isinstance(value, str) else ""

    @field_validator("store_type", "payment", "source", mode="before")
    @classmethod
    def clip_meta(cls, value):
        return (value or "").strip()[:40] if isinstance(value, str) else ""

    @field_validator("time", mode="before")
    @classmethod
    def clip_time(cls, value):
        text = (value or "").strip()[:16] if isinstance(value, str) else ""
        if not text:
            return ""
        norm = dates.normalize_time(text)
        if not norm:
            raise ValueError("invalid time")
        return norm


def _pt(value, name="amount", minimum=1):
    try:
        pt = to_pt(value)
    except Exception as error:
        raise Invalid(name) from error
    if pt < minimum or pt > policy.MAX_STORED_PT:
        raise Invalid(name)
    return pt


def _month(value):
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", value or ""):
        raise Invalid("month")
    return value


def _date(value):
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value or ""):
        raise Invalid("date")
    return value


def _time(value):
    valid = dates.normalize_time(value)
    if not valid:
        raise Invalid("time")
    return valid


def _entry_sort_key(row):
    created = row.get("created_utc", "")
    when = row.get("time") or (dates.local_time(created) if created else "")
    return (row.get("date", ""), when, created)


def _text(value, name, limit=80, required=False):
    if not isinstance(value, str) or (required and not value.strip()):
        raise Invalid(name)
    return value.strip()[:limit]


def trace_view(row, snippet=None):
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


EVAL_INTENTS = ("add", "income", "transfer", "person", "balance_check", "trade", "correct_last", "undo", "remaining", "ask", "request", "unknown")
TRACE_SOURCES = ("telegram", "web", "email", "job")
TRACE_STATUSES = ("ok", "error", "outsider")
DAY = re.compile(r"\d{4}-\d{2}-\d{2}")


def trace_filters(query):
    """OData clauses from checked values only, and a Python test for text, model and one flag."""
    where = []
    source, status, flag = query.get("source", ""), query.get("status", ""), query.get("flag", "")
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
    # created_utc is ISO text, so a day's rows sort between "day" and "day~" ("~" sorts after any time).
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

    def keep(row):
        if words and words not in (row.get("text", "") + " " + row.get("name", "")).lower():
            return False
        if model and model not in row.get("models", "").split(","):
            return False
        return flag in ("", "any") or flag in row.get("flags", "").split(",")

    return where, keep


def logged_cairo(created_utc):
    """When an entry was logged, in Cairo time, as "YYYY-MM-DD HH:MM". Its `date` is when the money moved."""
    if not created_utc:
        return ""
    return f"{dates.local_date(datetime.fromisoformat(created_utc))} {dates.local_time(created_utc)}"


def _parse_receipt(raw):
    if not raw:
        return None
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else None
    except ValueError:
        return None


def entry_view(row, names=None):
    names = names or {}
    logged = logged_cairo(row.get("created_utc", ""))
    view = {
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
            {"person": share["person"], "name": names.get(share["person"], share["person"]), "pt": share["pt"]}
            for share in policy.shares_of(row)
        ],
    }
    receipt = _parse_receipt(row.get("receipt"))
    merchant = row.get("merchant") or ((receipt or {}).get("merchant", ""))
    view["merchant"] = merchant
    view["merchant_key"] = row.get("merchant_key") or (policy.merchant_key(merchant) if merchant else "")
    if receipt:
        view["receipt"] = receipt
    return view


class WebApi:
    def __init__(self, core, secret, base_url, listen, agent=None, inbound_secret="", read_email=None, read_screenshot=None, notify=None, password_hash="", translate=None, traces=None, read_sms=None, read_mapping=None, suggest_budget=None, inbound_sms_secret=""):
        self.core = core
        self.read_sms = read_sms
        self.read_mapping = read_mapping
        self.suggest_budget = suggest_budget
        self.inbound_sms_secret = inbound_sms_secret
        self.store = core.store
        self.secret = secret
        self.base_url = base_url.rstrip("/")
        self.listen = listen
        self.agent = agent
        self.inbound_secret = inbound_secret
        self.read_email = read_email
        self.read_screenshot = read_screenshot
        self.notify = notify
        self.password_hash = password_hash
        self.translate = translate
        self.traces = traces
        self._static_cache = {}
        # ponytail: per-instance response cache busted on Store writes, same scope as Store._table_cache.
        self._dashboard_cache = {}
        self._dashboard_cache_version = -1

    # Entry point

    def handle(self, method, path, query, headers, body, now):
        path = "/" + path.strip("/")
        started = time.perf_counter_ns()
        with store_mod.timing_reads() as counts:
            if path == "/login":
                response = self._login(method, query, headers, body, now)
            elif path.startswith("/api/"):
                response = self._api(method, path[5:], query, headers, body, now)
            else:
                response = self._static(path, headers)
        total_ms = (time.perf_counter_ns() - started) / 1_000_000
        store_ms = counts[1] / 1_000_000
        secured = self._secured(response)
        secured.headers = dict(secured.headers) | {
            "Server-Timing": f'total;dur={total_ms:.2f}, store;desc="{counts[0]}";dur={store_ms:.2f}'
        }
        return secured

    @staticmethod
    def _secured(response):
        response.headers = SECURITY_HEADERS | response.headers
        return response

    def _origin_ok(self, headers):
        return headers.get("origin", "").rstrip("/") == self.base_url

    # Login

    @staticmethod
    def _login_page(message="", status=200):
        html = LOGIN_PAGE.format(message=message, form=LOGIN_FORM)
        return Response(status, html.encode(), content_type="text/html; charset=utf-8")

    def _login(self, method, query, headers, body, now):
        if method == "GET":
            return self._login_page()
        if method != "POST" or not self._origin_ok(headers):
            return _empty(403)
        # Checked before hashing, so a flood of guesses costs nothing once locked.
        if auth.is_locked(self.store, now):
            return self._login_page(LOGIN_LOCKED, 429)
        password = (parse_qs(body.decode(errors="replace")).get("password") or [""])[0]
        if not auth.password_matches(password, self.password_hash):
            auth.record_failure(self.store, now)
            locked = auth.is_locked(self.store, now)
            return self._login_page(LOGIN_LOCKED if locked else LOGIN_WRONG, 429 if locked else 401)
        auth.clear_failures(self.store)
        return Response(303, headers={"Location": "/", "Set-Cookie": auth.session_cookie(self.secret, now)})

    # API

    def _api(self, method, route, query, headers, body, now):
        if route == "inbound/thndr" and method == "POST":
            return self._inbound(headers, body, now)
        if route == "inbound/sms" and method == "POST":
            return self._inbound_sms(headers, body, now)
        if not auth.session_is_valid(self.secret, headers.get("cookie"), now):
            return _empty(401)
        if method != "GET" and not self._origin_ok(headers):
            return _empty(403)
        for pattern, handlers in self._routes():
            match = re.fullmatch(pattern, route)
            if match and method in handlers:
                try:
                    return handlers[method](*match.groups(), query=query, headers=headers, body=body, now=now)
                except Invalid as error:
                    return _json({"error": str(error)}, 400)
                except ResourceNotFoundError:
                    return _empty(404)
        return _empty(404)

    def _routes(self):
        routes = [
            (r"home", {"GET": self.home}),
            (r"translate", {"POST": self.translate_view}),
            (r"message", {"POST": self.message}),
            (r"voice", {"POST": self.voice}),
            (r"screenshot", {"POST": self.screenshot}),
            (r"entries", {"GET": self.entries, "POST": self.add_entry}),
            (r"export", {"GET": self.export_csv}),
            (r"import/file", {"POST": self.import_file}),
            (r"import/sms", {"POST": self.import_sms}),
            (r"import", {"POST": self.save_import}),
            (r"imports", {"GET": self.import_history}),
            (r"imports/([\w-]+)", {"DELETE": self.undo_import}),
            (r"entries/categorize", {"POST": self.categorize_entries}),
            (r"entries/bulk", {"POST": self.bulk_entries}),
            (r"entries/([\w-]+)/categorize", {"POST": self.categorize_entry}),
            (r"entries/([\w-]+)/receipt", {"PATCH": self.patch_receipt}),
            (r"entries/([\w-]+)/reimburse", {"GET": self.reimburse_candidates_view, "POST": self.reimburse_entry}),
            (r"entries/([\w-]+)/restore", {"POST": self.restore_entry}),
            (r"entries/([\w-]+)", {"GET": self.get_entry, "PATCH": self.edit_entry, "DELETE": self.delete_entry}),
            (r"runs/([\w-]+)/undo", {"POST": self.undo_run}),
            (r"planner", {"GET": self.planner_view}),
            (r"planner/suggest", {"POST": self.suggest_budget_view}),
            (r"goals", {"POST": self.add_goal}),
            (r"goals/([\w-]+)", {"PATCH": self.edit_goal, "DELETE": self.delete_goal}),
            (r"plans/(\d{4}-\d{2})", {"PUT": self.save_plan}),
            (r"income/([\w-]+)/split", {"POST": self.split_income}),
            (r"paths", {"POST": self.add_path}),
            (r"paths/([\w-]+)", {"PATCH": self.edit_path, "DELETE": self.delete_path}),
            (r"pool/start", {"PUT": self.set_pool_start}),
            (r"settings", {"GET": self.settings, "PATCH": self.save_settings}),
            (r"backup", {"GET": self.backup_json}),
            (r"backup/send", {"POST": self.send_backup}),
            (r"restore", {"POST": self.restore_backup}),
            (r"reset", {"POST": self.reset_all}),
            (r"accounts", {"POST": self.add_account}),
            (r"accounts/([\w-]+)", {"PATCH": self.edit_account}),
            (r"categories", {"GET": self.categories_tree, "POST": self.create_category}),
            (r"categories/analytics", {"GET": self.categories_analytics}),
            (r"categories/move", {"POST": self.move_category}),
            (r"categories/delete", {"POST": self.delete_category}),
            (r"categories/tidy", {"POST": self.tidy_categories}),
            (r"categories/command/preview", {"POST": self.preview_category_command}),
            (r"categories/command/apply", {"POST": self.apply_category_command}),
            (r"categories/rebuild", {"POST": self.rebuild_categories}),
            (r"categories/review", {"GET": self.categories_review}),
            (r"categories/review/([\w-]+)/resolve", {"POST": self.resolve_category_review}),
            (r"categories/(.+)", {"PATCH": self.edit_category}),
            (r"catrules", {"GET": self.list_catrules, "POST": self.create_catrule}),
            (r"catrules/test", {"POST": self.test_catrule}),
            (r"catrules/([\w-]+)", {"PATCH": self.patch_catrule, "DELETE": self.delete_catrule}),
            (r"learned", {"GET": self.learned}),
            (r"lessons/(.+)", {"DELETE": self.delete_lesson}),
            (r"merchants", {"GET": self.merchants_list}),
            (r"merchants/(.+)/amount-rules/(\d+)", {"DELETE": self.delete_merchant_rule}),
            (r"merchants/(.+)", {"PATCH": self.patch_merchant}),
            (r"people", {"GET": self.people}),
            (r"people/(.+)/settle", {"POST": self.settle_person}),
            (r"dashboard", {"GET": self.dashboard}),
            (r"dashboard/prefs", {"PUT": self.save_dashboard_prefs}),
            (r"investments", {"GET": self.investments_view}),
            (r"trades", {"POST": self.add_trade}),
            (r"trades/([\w-]+)", {"DELETE": self.delete_trade}),
            (r"valuations", {"POST": self.add_valuation}),
            (r"traces", {"GET": self.traces_page}),
            (r"traces/stats", {"GET": self.trace_stats}),
            (r"traces/([\w-]+)", {"GET": self.trace_detail, "DELETE": self.delete_trace}),
            (r"traces/([\w-]+)/media/(\d+)", {"GET": self.trace_media}),
            (r"traces/([\w-]+)/flag", {"POST": self.flag_trace, "DELETE": self.clear_trace_flag}),
            (r"traces/([\w-]+)/eval", {"POST": self.save_eval_case}),
            (r"evalcases", {"GET": self.eval_cases}),
            (r"evalcases/([\w-]+)", {"DELETE": self.delete_eval_case}),
            (r"evalcases/([\w-]+)/audio", {"GET": self.eval_case_audio}),
        ]
        if self.agent:
            return routes + self.agent.web_routes()
        return routes + [
            (r"inbox", {"GET": self._fallback_inbox}),
            (r"proposals/([\w-]+)/approve", {"POST": self._fallback_approve}),
            (r"proposals/([\w-]+)/reject", {"POST": self._fallback_reject}),
        ]

    def _names(self):
        return {row["RowKey"]: row["name"] for row in self.store.rows("people")}

    def _body(self, body):
        try:
            return json.loads(body or b"{}")
        except ValueError as error:
            raise Invalid("body") from error

    # Home and logging

    def home(self, *, query=None, now, **_):
        rows_live = self.store.rows("transactions", "deleted eq false")
        month = self.core.free(now, live_rows=rows_live)
        rows = sorted(rows_live, key=_entry_sort_key, reverse=True)[:RECENT_ENTRIES]
        names = self._names()
        pending = self.core.pending_question(now)
        unsplit = self.core.unsplit_income(now, live_rows=rows_live)
        today = now.astimezone(dates.TZ).date()
        config = self.core._config(create=False)
        pace_start = (query or {}).get("pace_start") or config.get("pace_start", "")
        on_track = planner.spending_pace(month.free_rows, month.budget_pt, month.key, today, pool_start=month.start, pace_start=pace_start)
        if month.start:
            pool_state = "empty" if (month.budget_pt == 0 and month.split_count == 0) else "active"
            formula = planner.pool_formula_inputs(
                mode="income",
                pool_opening_pt=month.opening_pt,
                split_in_pt=month.split_in_pt,
                spent_pt=month.used_pt,
                budget_pt=month.budget_pt,
                remaining_pt=month.remaining_pt,
                days_in_period=on_track["days_in_period"],
            )
        else:
            pool_state = ""
            formula = planner.pool_formula_inputs(
                mode="monthly",
                pool_opening_pt=0,
                split_in_pt=month.budget_pt,
                spent_pt=month.used_pt,
                budget_pt=month.budget_pt,
                remaining_pt=month.remaining_pt,
                days_in_period=on_track["days_in_period"],
            )
        active_goals = self.store.rows("goals", "status eq 'active'")
        if active_goals:
            plans = self.store.rows("plans")
            splits = self.core.splits(live_rows=rows_live)
            goals = sorted(
                (planner.goal_view(goal, plans, month.key, splits) for goal in active_goals),
                key=lambda goal: goal["priority"],
            )[:4]
        else:
            goals = []
        valuations = self.store.rows("valuations")
        trades = [row for row in self.store.rows("trades") if not row.get("deleted")]
        account_views = self._account_views(rows=rows_live, valuations=valuations, trades=trades)
        money = planner.money_now(self.core.read_accounts(), rows_live, valuations, trades)
        liquid_pt = sum(acc["balance_pt"] for acc in account_views if not acc.get("archived") and acc.get("liquid"))
        valued_inv = [acc for acc in account_views if not acc.get("archived") and not acc.get("liquid") and acc["has_valuation"]]
        investments_pt = sum(acc["value_pt"] for acc in valued_inv) if valued_inv else None
        investments_at_cost = bool(valued_inv) and any(acc.get("at_cost") for acc in valued_inv)
        snap = self.store.get("state", "bank_snapshot")
        bank_snapshot = None
        if snap and snap.get("balance_pt") is not None:
            cash_accs = [acc for acc in account_views if not acc.get("archived") and acc.get("type") == "cash"]
            bank_accs = [acc for acc in account_views if not acc.get("archived") and acc.get("type") == "bank"]
            if bank_accs and cash_accs:
                est_cash_pt = sum(acc["balance_pt"] for acc in cash_accs)
            else:
                est_cash_pt = max(0, liquid_pt - int(snap["balance_pt"]))
            bank_snapshot = {
                "balance_pt": int(snap["balance_pt"]),
                "card_last4": snap.get("card_last4", ""),
                "date": snap.get("date", ""),
                "time": snap.get("time", ""),
                "estimated_cash_pt": est_cash_pt,
            }
        return _json(
            {
                "mode": "income" if month.start else "monthly",
                "pool_start": month.start,
                "pace_start": config.get("pace_start", ""),
                "pool_state": pool_state,
                "pool_opening_pt": month.opening_pt,
                "split_in_pt": month.split_in_pt,
                "formula": formula,
                "unsplit_pt": sum(row["amount_pt"] for row in unsplit),
                "unsplit_count": len(unsplit),
                "month": month.key,
                "budget_pt": month.budget_pt,
                "used_pt": month.used_pt,
                "remaining_pt": month.remaining_pt,
                "count": len(month.free_rows),
                "guidance": self.core.runway(month, now, live_rows=rows_live) if month.start else planner.guidance(month.used_pt, month.budget_pt, now),
                "on_track": on_track,
                "goals": goals,
                "pending": pending,
                "pending_choices": self.core.pending_choices(now),
                "pending_type": (self.core.pending_question_meta(now) or {}).get("type", ""),
                "recent": [entry_view(row, names) for row in rows],
                "accounts": account_views,
                "liquid_pt": liquid_pt,
                "investments_pt": investments_pt,
                "investments_at_cost": investments_at_cost,
                "net_worth_pt": money["total_pt"],
                "categories": sorted(row["canonical"] for row in self.store.rows("categories")),
                "merchants": sorted({row["name"] for row in self.store.rows("merchants") if row.get("name")}),
                "people": [{"key": key, "name": name} for key, name in names.items()],
                "reads_screenshots": bool(self.read_screenshot),
                "bank_snapshot": bank_snapshot,
                "insight": (self.store.get("state", "insight") or {}).get("text", "") if self.agent else "",
                "empty": False if rows_live else self.core.is_empty_for_restore(),
            }
        )

    def _claimed_reply(self, message_id, now):
        row = self.store.get("state", f"msg-web-{message_id}") or {}
        raw = row.get("payload") or ""
        expires = row.get("expires_at") or ""
        if not raw or not expires:
            return {"reply": ""}
        try:
            if datetime.fromisoformat(expires) <= now:
                return {"reply": ""}
            loaded = json.loads(raw)
            return loaded if isinstance(loaded, dict) else {"reply": ""}
        except (TypeError, ValueError):
            return {"reply": ""}

    def _remember_claim(self, message_id, payload, now):
        raw = json.dumps(payload, ensure_ascii=False)
        if len(raw.encode("utf-8")) > 48_000:
            minimal = {k: payload[k] for k in ("reply", "undo", "question", "choices", "heard") if k in payload}
            raw = json.dumps(minimal, ensure_ascii=False)
        self.store.merge(
            "state",
            f"msg-web-{message_id}",
            {"payload": raw, "expires_at": (now + timedelta(minutes=CLAIM_TTL_MINUTES)).isoformat()},
        )
        return payload

    def message(self, *, body, now, **_):
        data = self._body(body)
        message_id = _text(data.get("id"), "id", 64, True)
        text = _text(data.get("text"), "text", 500, True)
        if not self.store.claim("web", message_id):
            return _json(self._claimed_reply(message_id, now))
        turn = {}
        with self.core.collecting_saved() as saved:
            if text.startswith("/"):
                reply = self.core.command(text, now).text
            else:
                reply = self.core.handle_text(text, "text", "web", message_id, now, self._on_ask(now, turn))
        meta = (self._audit_saved(saved, now) if saved else {}) | _undo(turn)
        meta |= self._question_meta(reply, saved, meta, now, text=text)
        payload = {"reply": self._localize_reply(reply, data.get("lang"))} | meta
        return _json(self._remember_claim(message_id, payload, now))

    def _question_meta(self, reply, saved, meta, now, text=""):
        if saved or meta:
            return {}
        info = self.core.pending_question_meta(now, reply=reply, text=text)
        if not info:
            return {}
        out = {"question": info}
        if info.get("choices"):
            out["choices"] = info["choices"]
        return out

    def _localize_reply(self, reply, lang):
        if not reply or lang not in ("en", "ar"):
            return reply
        mapped = self._translate_batch([reply], lang)
        return mapped.get(reply.strip(), reply)

    def _sms_raw_text(self, value):
        from falousi import readers

        return _text(value, "raw_text", readers.MAX_SMS_CHARS)

    def _translate_batch(self, texts, target_lang):
        if self.translate:
            return self.translate(texts, target_lang)
        from falousi import translate as tr_mod

        return tr_mod.translate_texts(None, "", texts, target_lang, store=self.store)

    def translate_view(self, *, body, **_):
        data = self._body(body)
        target = data.get("target", "en")
        if target not in ("en", "ar"):
            raise Invalid("target")
        raw_texts = data.get("texts")
        if not isinstance(raw_texts, list):
            raise Invalid("texts")
        from falousi import translate as tr_mod

        cleaned = [str(item)[:tr_mod.MAX_TEXT_LEN] for item in raw_texts[:tr_mod.MAX_BATCH] if isinstance(item, str) and item.strip()]
        return _json({"translations": self._translate_batch(cleaned, target)})

    def _on_ask(self, now, turn):
        """The capture bar's question goes to the chat in this request; `turn` gets its run, for the undo link."""
        if not self.agent:
            return None

        def ask(question):
            turn.update(self.agent.chat_turn(question, now, source="web"))
            return turn["text"]

        return ask

    def screenshot(self, *, headers, body, now, **_):
        """Images stay in memory for the length of this call."""
        if not self.read_screenshot:
            return _empty(404)
        message_id = _text(headers.get("x-message-id"), "id", 64, True)
        if not body or len(body) > MAX_AUDIO_BYTES:
            raise Invalid("image")
        if not self.store.claim("web", message_id):
            return _json(self._claimed_reply(message_id, now))
        raw_type = (headers.get("content-type") or "image/jpeg").split(";", 1)[0].strip().lower()
        media_type = "image/jpeg" if raw_type in ("", "image/jpg") or not raw_type.startswith("image/") else raw_type
        result = self.read_screenshot(body, media_type)
        with self.core.collecting_saved() as saved:
            reply = self.core.handle_screenshot(result, "web", message_id, now)
        meta = self._audit_saved(saved, now) if saved else {}
        meta |= self._question_meta(reply, saved, meta, now)
        payload = {"reply": reply} | meta
        return _json(self._remember_claim(message_id, payload, now))

    def _inbound(self, headers, body, now):
        """Forged mail changes nothing: every check answers the same empty 200, and only then is the mail read."""
        given = headers.get("x-inbound-secret", "")
        if not self.inbound_secret or not hmac.compare_digest(given.encode(), self.inbound_secret.encode()):
            trace.outsider("bad_secret")
            return _empty(200)
        data = self._body(body)
        from falousi import readers

        if not readers.sender_is_allowed(data.get("from")) or not readers.dkim_passed(data.get("authentication_results")):
            return _empty(200)
        if not self.read_email:
            return _empty(503)  # switched off until Gate G1b: the script keeps the mail and tries again
        reference = _text(data.get("id"), "id", 100, True)
        if not self.store.claim("email", reference):
            return _empty(200)
        result = self.read_email(_text(data.get("subject", ""), "subject", 300), _text(data.get("body", ""), "body", 100_000))
        trades = [
            {
                "ticker": trade.ticker,
                "side": trade.side,
                "quantity": trade.quantity,
                "price_pt": to_pt(trade.price),
                "fees_pt": to_pt(trade.fees or 0),
                "date": trade.date or "",
            }
            for trade in result.trades
        ]
        balance = to_pt(result.balance) if result.balance is not None and result.balance >= 0 else None
        if result.confidence == "low":
            if trades or balance is not None or result.doc != "other":
                self._propose_review(trades, balance, reference, now)
            return _empty(200)
        for trade in trades:
            self.core.save_trade(trade, trade["date"] or dates.local_date(now), "email", reference, now)
            if self.notify:
                self.notify(
                    messages.EMAIL_TRADE.format(
                        side=messages.SIDES[trade["side"]], quantity=f"{trade['quantity']:g}", ticker=trade["ticker"], price=fmt(trade["price_pt"])
                    )
                )
        if balance is not None:
            self.core.save_valuation(self.core.default_investment_account(), "", balance, dates.local_date(now), "email", now)
        return _empty(200)

    def _propose_review(self, trades, balance, reference, now):
        payload = {"trades": trades, "balance_pt": balance, "ref": reference}
        proposals.save(self.store, "email_review", payload, messages.EMAIL_REVIEW, "", now)

    @staticmethod
    def _extract_sms_payload(body):
        raw_str = body.decode("utf-8", errors="replace") if isinstance(body, (bytes, bytearray)) else str(body or "")
        sender, received_at, text = "", "", raw_str
        try:
            parsed = json.loads(raw_str)
            if isinstance(parsed, dict):
                text = str(parsed.get("text") or "")
                sender = str(parsed.get("sender") or "")[:80]
                received_at = str(parsed.get("received_at") or "")[:40]
        except ValueError:
            pass
        return text.strip()[:2000], sender, received_at

    def _inbound_sms(self, headers, body, now):
        """iOS Shortcut / webhook SMS endpoint: authenticates secret, runs $0 pre-filter, discards non-money."""
        given = headers.get("x-sms-secret", "")
        if not self.inbound_sms_secret or not hmac.compare_digest(given.encode(), self.inbound_sms_secret.encode()):
            trace.outsider("bad_secret")
            return _empty(200)
        text, sender, received_at = self._extract_sms_payload(body)
        if not text or not policy.looks_like_money_sms(text):
            trace.drop()
            return _json({"ok": True, "status": "ignored"})
        if not self.read_sms:
            return _empty(503)
        if usage.over_cap(self.store, now):
            return _json({"ok": False, "error": "ai_cap"}, 429)
        out = self.core.ingest_sms(text, sender=sender, received_at=received_at, read_sms=self.read_sms, notify=self.notify, now=now)
        if out.get("status") == "ignored":
            trace.drop()
        return _json(out)

    def reimburse_candidates_view(self, row_key, **_):
        row = self.store.get("transactions", row_key)
        if not row or row.get("deleted"):
            return _empty(404)
        names = self._names()
        recent = self.core._recent_live_rows(row["date"], days=3)
        cands = policy.reimbursement_candidates(row, recent)
        return _json({"candidates": [entry_view(c["row"], names) for c in cands]})

    def reimburse_entry(self, row_key, *, body, now, **_):
        data = self._body(body)
        other_id = _text(data.get("other_id") or data.get("transfer_id") or "", "transfer_id", 80, True)
        person = _text(data.get("person") or "", "person", 40)
        row = self.store.get("transactions", row_key)
        other = self.store.get("transactions", other_id)
        if not row or row.get("deleted") or not other or other.get("deleted"):
            return _empty(404)
        exp_id, trf_id = (row_key, other_id) if row["kind"] in ("free", "fixed") else (other_id, row_key)
        try:
            run_id, exp_u, trf_u = self.core.link_reimbursement(exp_id, trf_id, person_name=person, now=now)
        except ValueError as error:
            raise Invalid(str(error)) from error
        names = self._names()
        return _json({"ok": True, "expense": entry_view(exp_u, names), "transfer": entry_view(trf_u, names), "undo": {"run_id": run_id}})

    def _fallback_inbox(self, *, now, **_):
        open_props = [
            {"id": row["RowKey"], "type": row["type"], "payload": json.loads(row["payload"]), "reason": row["reason"]}
            for row in self.store.rows("proposals", "status eq 'open'")
        ]
        return _json({"proposals": open_props, "runs": [], "insight": "", "notes": [], "followups": [], "usage": {"usd": round(usage.month_usd(self.store, now), 2), "cap": usage.cap_usd(), "over": usage.over_cap(self.store, now)}})

    def _fallback_approve(self, key, *, now, **_):
        row = self.store.get("proposals", key)
        if not row or row["status"] != "open":
            return _empty(404)
        try:
            proposals.apply(self.core, row["type"], json.loads(row["payload"]), now)
        except ValueError as error:
            raise Invalid(str(error)) from error
        self.store.merge("proposals", key, {"status": "approved"})
        return _json({"ok": True})

    def _fallback_reject(self, key, **_):
        if not self.store.get("proposals", key):
            return _empty(404)
        self.store.merge("proposals", key, {"status": "rejected"})
        return _json({"ok": True})

    def voice(self, *, headers, body, now, **_):
        message_id = _text(headers.get("x-message-id"), "id", 64, True)
        if len(body) > MAX_AUDIO_BYTES:
            raise Invalid("audio")
        if not self.store.claim("web", message_id):
            return _json(self._claimed_reply(message_id, now))
        seconds = int(float(headers.get("x-seconds") or 0))
        refusal = self.core.voice_refusal(seconds, now)
        if refusal:
            return _json(self._remember_claim(message_id, {"reply": refusal}, now))
        heard = self.listen(body, headers.get("content-type", "audio/webm")).strip()
        if not heard:
            return _json(self._remember_claim(message_id, {"reply": self.core.failure_text()}, now))
        turn = {}
        with self.core.collecting_saved() as saved:
            reply = self.core.handle_text(heard, "voice", "web", message_id, now, self._on_ask(now, turn))
        meta = (self._audit_saved(saved, now) if saved else {}) | _undo(turn)
        meta |= self._question_meta(reply, saved, meta, now, text=heard)
        payload = {"reply": self._localize_reply(reply, headers.get("x-lang")), "heard": heard} | meta
        return _json(self._remember_claim(message_id, payload, now))

    # Entries

    def entries(self, *, query, now, **_):
        month = query.get("month") or dates.current_month(now)
        from_date = (query.get("from") or "").strip()
        to_date = (query.get("to") or "").strip()
        if (from_date or to_date) and "month" not in query:
            rows = (
                self.store.transactions_since(dates.day_start_ms(from_date))
                if from_date
                else self.store.rows("transactions", "deleted eq false")
            )
            rows = [
                row
                for row in rows
                if (not from_date or row["date"] >= from_date) and (not to_date or row["date"] <= to_date)
            ]
        else:
            rows = self.store.rows("transactions", "deleted eq false") if month == "all" else self.core.month_rows(_month(month))
        account = (query.get("account") or "").strip()
        if account:
            rows = [row for row in rows if row.get("account") == account]
        category = (query.get("category") or "").strip()
        if category:
            ck = policy.category_key(category)
            rows = [
                row
                for row in rows
                if policy.in_category(row.get("category", ""), ck)
                or any(policy.in_category(ln.get("category", ""), ck) for ln in ((_parse_receipt(row.get("receipt")) or {}).get("lines") or []))
            ]
        category_id = (query.get("category_id") or "").strip()
        if category_id:
            from falousi import taxonomy

            nodes = taxonomy.load_nodes(self.store)
            if category_id == "__uncategorized__":
                rows = [r for r in rows if not (r.get("category_id") or r.get("category") or "").strip()]
            else:
                node = taxonomy.resolve_node(nodes, category_id)
                nid = node["id"] if node else category_id
                npath = node["canonical"] if node else ""
                rows = [
                    r for r in rows
                    if (r.get("category_id") and taxonomy.is_descendant(nodes, r["category_id"], nid))
                    or (npath and policy.in_category(r.get("category", ""), policy.category_key(npath)))
                ]
        if query.get("needs_review") in ("1", "true"):
            rows = [r for r in rows if r.get("category_needs_review")]
        item = (query.get("item") or "").strip()
        if item:
            item_norm = policy.normalize(item)
            item_k = policy.table_key(item_norm) or item_norm
            filtered = []
            for row in rows:
                note = str(row.get("note") or row.get("category") or "")
                note_norm = policy.normalize(note)
                if note_norm == item_norm or (policy.table_key(note_norm) or note_norm) == item_k:
                    filtered.append(row)
                    continue
                rec = _parse_receipt(row.get("receipt"))
                if rec and any(
                    (policy.table_key(policy.normalize(ln.get("item_key") or ln.get("original") or ln.get("name") or "")) == item_k)
                    or policy.normalize(ln.get("name") or "") == item_norm
                    or policy.normalize(ln.get("original") or "") == item_norm
                    for ln in (rec.get("lines") or ())
                ):
                    filtered.append(row)
            rows = filtered
        merchant = (query.get("merchant") or "").strip()
        if merchant:
            mk = policy.merchant_key(merchant)
            accepted = {mk} if mk else set()
            if "merchants" in store_mod.PARTITIONS:
                for m in self.store.rows("merchants"):
                    keys = {m["RowKey"], policy.merchant_key(m.get("name") or "")}
                    keys.update(policy.merchant_key(a) or a for a in policy.merchant_aliases(m))
                    if mk and mk in keys:
                        accepted.update(k for k in keys if k)
            filtered = []
            for row in rows:
                rec = _parse_receipt(row.get("receipt"))
                rm = str(row.get("merchant") or (rec.get("merchant") if rec else "") or "")
                rmk = row.get("merchant_key") or (policy.merchant_key(rm) if rm else "")
                if (rmk and rmk in accepted) or (not accepted and rm == merchant):
                    filtered.append(row)
            rows = filtered
        source = (query.get("source") or "").strip()
        if source:
            rows = [row for row in rows if row.get("source") == source]
        rows = sorted(rows, key=_entry_sort_key, reverse=True)
        names = self._names()
        return _json({
            "month": month,
            "entries": [entry_view(row, names) for row in rows],
            "days": planner.day_groups(rows),
            "summary": planner.entries_summary(rows),
        })

    def export_csv(self, *, query, now, **_):
        month = query.get("month") or dates.current_month(now)
        rows = self.store.rows("transactions", "deleted eq false") if month == "all" else self.core.month_rows(_month(month))
        from falousi import export

        return Response(
            200,
            export.transactions_csv(rows),
            headers={"Content-Disposition": f'attachment; filename="falousi-{month}.csv"'},
            content_type="text/csv; charset=utf-8",
        )

    def add_entry(self, *, body, now, **_):
        data = self._body(body)
        kind = data.get("kind", "free")
        if kind not in FORM_KINDS:
            raise Invalid("kind")
        others = [
            {"person": _text(other.get("person"), "person", 40, True), "pt": _pt(other.get("amount")), "paid": bool(other.get("paid"))}
            for other in data.get("others") or []
        ]
        amount = _pt(data.get("amount"))
        if sum(other["pt"] for other in others) > amount:
            raise Invalid("others")
        person = _text(data.get("person", ""), "person", 40)
        if kind in ("to_person", "from_person") and not person:
            raise Invalid("person")
        cat_input = _text(data.get("category", ""), "category", policy.CATEGORY_MAX)
        item = {
            "amount_pt": amount,
            "note": _text(data.get("note", ""), "note"),
            "kind": kind,
            "category": cat_input,
            "category_source": "owner" if cat_input else "",
            "goal_id": _text(data.get("goal_id", ""), "goal", 40),
            "goal": "",
            "person": person,
            "paid_by": _text(data.get("paid_by", ""), "paid_by", 40),
            "others": others,
        }
        self.core._config()
        entry_date = _date(data.get("date") or dates.local_date(now))
        entry_time = _time(data.get("time") or dates.local_time(now.isoformat()))
        account = _text(data.get("account", ""), "account", 40) or self.core.default_account()
        to_account = _text(data.get("to_account", ""), "to_account", 40)
        if kind == "transfer" and (not to_account or to_account == account):
            raise Invalid("to_account")
        known = {row["RowKey"] for row in self.store.rows("accounts")}
        if account not in known or (to_account and to_account not in known):
            raise Invalid("account")
        with self.core.collecting_saved() as saved:
            result = self.core.save_form_entry(item, account, to_account, entry_date, _text(data.get("id", ""), "id", 64), now, time=entry_time)
        return _json(result | (self._audit_saved(saved, now) if saved else {}))

    def _understood_view(self, view, rows):
        accounts = {row["RowKey"]: row["name"] for row in self.core.read_accounts()}
        receipt = view.get("receipt") or {}
        items = [line.get("name", "") for line in (receipt.get("lines") or []) if line.get("name")]
        if not items and len(rows) > 1:
            items = [row.get("note", "") for row in rows if row.get("note")]
        account_id = view.get("account") or ""
        return {
            "amount_pt": view["amount_pt"],
            "merchant": view.get("merchant") or "",
            "items": items,
            "time": view.get("time") or "",
            "account": account_id,
            "account_name": accounts.get(account_id, account_id),
            "note": view.get("note") or "",
        }

    def _audit_saved(self, rows, now):
        from falousi.audit import Audit

        run_id = store_mod.time_key(dates.epoch_ms(now), uuid4().hex[:8])
        audit = Audit(self.store)
        for row in rows:
            audit.record(run_id, "transactions", row["RowKey"], "add", None, row, now)
        names = self._names()
        view = entry_view(rows[0], names)
        return {
            "entry": view,
            "undo": {"run_id": run_id, "changes": len(rows)},
            "understood": self._understood_view(view, rows),
        }

    def undo_run(self, run_id, **_):
        from falousi.audit import Audit

        undone = self.agent.undo_run(run_id) if self.agent else Audit(self.store).undo(run_id)
        return _json({"undone": undone})

    def get_entry(self, row_key, **_):
        row = self.store.get("transactions", row_key)
        if not row or row.get("deleted"):
            return _empty(404)
        return _json({"entry": entry_view(row, self._names())})

    def categorize_entry(self, row_key, *, body=b"", now, **_):
        row = self.store.get("transactions", row_key)
        if not row or row.get("deleted"):
            return _empty(404)
        draft = dict(row)
        if body:
            data = self._body(body)
            if "note" in data:
                draft["note"] = _text(data.get("note", ""), "note")
            if "merchant" in data:
                m = _text(data.get("merchant", ""), "merchant")
                draft["merchant"] = m
                draft["merchant_key"] = policy.merchant_key(m) if m else ""
            if "kind" in data and data["kind"] in CATEGORY_KINDS:
                draft["kind"] = data["kind"]
        return _json({"category": self.core._call_suggest_category(draft, now, force_ai=True)})

    def categorize_entries(self, *, body, now, **_):
        data = self._body(body)
        raw_month = data.get("month") or dates.current_month(now)
        month = "all" if raw_month == "all" else _month(raw_month)
        return _json(self.core.categorize_month(month, now))

    def _resolve_person_key(self, data, row):
        if data.get("person"):
            return self.core._person(_text(data["person"], "person", 40, True))
        if "person" in data:
            raise Invalid("person")
        raw_shares = data.get("shares")
        if isinstance(raw_shares, list) and len(raw_shares) == 1 and isinstance(raw_shares[0], dict) and raw_shares[0].get("person"):
            return self.core._person(_text(raw_shares[0]["person"], "person", 40, True))
        existing = policy.shares_of(row)
        if existing:
            return existing[0]["person"]
        raise Invalid("person")

    def _parse_edit_shares(self, data, row, eff_amount):
        if "shares" in data:
            raw_shares = data["shares"]
            if not isinstance(raw_shares, list):
                raise Invalid("shares")
        else:
            raw_shares = policy.shares_of(row)

        paid_by = _text(data.get("paid_by", ""), "paid_by", 40)
        parsed = []
        for s in raw_shares:
            if not isinstance(s, dict):
                raise Invalid("shares")
            p_name = _text(s.get("person"), "person", 40, True)
            if s.get("pt") is not None:
                val = s["pt"]
                if isinstance(val, bool) or not isinstance(val, int) or abs(val) > policy.MAX_STORED_PT:
                    raise Invalid("shares")
                spt = val
            else:
                amt = s.get("amount")
                try:
                    raw_num = float(amt)
                except (TypeError, ValueError) as error:
                    raise Invalid("shares") from error
                spt = -_pt(-amt, "shares", 0) if raw_num < 0 else _pt(amt, "shares", 0)
            if spt:
                parsed.append({"person": self.core._person(p_name), "pt": spt})

        if paid_by and paid_by != "me":
            payer = parsed[0]["person"] if (paid_by == "other" and parsed) else self.core._person(paid_by if paid_by != "other" else _text(data.get("person"), "person", 40, True))
            return {"amount_pt": 0, "my_share_pt": eff_amount, "shares": json.dumps([{"person": payer, "pt": -eff_amount}], ensure_ascii=False)}

        if not parsed:
            return {"amount_pt": eff_amount, "my_share_pt": eff_amount, "shares": ""}
        if all(s["pt"] < 0 for s in parsed) and (data.get("amount") == 0 or ("amount" not in data and row.get("amount_pt") == 0)):
            return {"amount_pt": 0, "my_share_pt": sum(-s["pt"] for s in parsed), "shares": json.dumps(parsed, ensure_ascii=False)}
        if any(s["pt"] < 0 for s in parsed):
            raise Invalid("shares")
        others = sum(s["pt"] for s in parsed)
        if others > eff_amount:
            raise Invalid("others")
        return {"amount_pt": eff_amount, "my_share_pt": eff_amount - others, "shares": json.dumps(parsed, ensure_ascii=False)}

    def _edit_core_fields(self, data, row):
        fields = {}
        if "note" in data:
            fields["note"] = _text(data["note"], "note")
        if "date" in data:
            fields["date"] = _date(data["date"])
        if "time" in data:
            fields["time"] = _time(data["time"])
        if "account" in data:
            if not self.store.get("accounts", data["account"]):
                raise Invalid("account")
            fields["account"] = data["account"]
        if "kind" in data:
            if data["kind"] not in FORM_KINDS:
                raise Invalid("kind")
            fields["kind"] = data["kind"]
        eff_kind = fields.get("kind", row["kind"])
        if "category" in data or "category_id" in data:
            if eff_kind in CATEGORY_KINDS:
                from falousi import taxonomy

                cat_val = ""
                cat_id = ""
                if data.get("category_id"):
                    node = taxonomy.load_nodes(self.store).get(str(data["category_id"]).strip())
                    if node:
                        cat_id, cat_val = node["id"], node["canonical"]
                if not cat_val and "category" in data:
                    cat_val = self.core.category(_text(data["category"], "category", policy.CATEGORY_MAX))
                    cat_id = self.core._category_id_of(cat_val) if cat_val else ""
                fields["category"] = cat_val
                fields["category_id"] = cat_id
                fields["category_source"] = "owner" if cat_val else ""
                fields["category_confidence"] = 1.0 if cat_val else 0.0
                fields["category_needs_review"] = False
            else:
                fields["category"] = ""
                fields["category_id"] = ""
                fields["category_source"] = ""
                fields["category_needs_review"] = False
        elif eff_kind not in CATEGORY_KINDS and (row.get("category") or row.get("category_source")):
            fields["category"] = ""
            fields["category_id"] = ""
            fields["category_source"] = ""
            fields["category_needs_review"] = False
        if eff_kind != "refund" and row.get("refund_of"):
            fields["refund_of"] = ""
        if eff_kind == "goal":
            if "goal_id" in data:
                gid = _text(data["goal_id"] or "", "goal", 40)
                if gid and not self.store.get("goals", gid):
                    raise Invalid("goal")
                fields["goal_id"] = gid
        elif row.get("goal_id") or "goal_id" in data:
            fields["goal_id"] = ""
        return fields

    def _edit_transfer_and_shares(self, data, row, fields):
        eff_kind = fields.get("kind", row["kind"])
        eff_account = fields.get("account", row["account"])
        if "amount" in data:
            eff_amount = _pt(data["amount"])
        elif row["amount_pt"] == 0 and row.get("my_share_pt"):
            eff_amount = row["my_share_pt"]
        else:
            eff_amount = row["amount_pt"]

        if eff_kind == "transfer":
            to_acc = _text(data.get("to_account") or "", "to_account", 40) if "to_account" in data else row.get("to_account", "")
            if not to_acc or to_acc == eff_account or not self.store.get("accounts", to_acc):
                raise Invalid("to_account")
            fields["to_account"] = to_acc
        else:
            if data.get("to_account"):
                raise Invalid("to_account")
            if row.get("to_account") or "to_account" in data:
                fields["to_account"] = ""

        if eff_kind in ("to_person", "from_person"):
            person_key = self._resolve_person_key(data, row)
            sign = 1 if eff_kind == "to_person" else -1
            fields["amount_pt"] = eff_amount
            fields["my_share_pt"] = 0
            fields["shares"] = json.dumps([{"person": person_key, "pt": sign * eff_amount}], ensure_ascii=False)
        elif eff_kind in ("transfer", "income", "refund"):
            if data.get("shares"):
                raise Invalid("shares")
            if "amount" in data or row["amount_pt"] != eff_amount:
                fields["amount_pt"] = eff_amount
            fields["my_share_pt"] = eff_amount
            if row.get("shares") or "shares" in data:
                fields["shares"] = ""
        elif "shares" in data or "paid_by" in data or "person" in data:
            fields |= self._parse_edit_shares(data, row, eff_amount)
        elif "kind" in fields and row["kind"] in ("to_person", "from_person"):
            fields["amount_pt"] = eff_amount
            fields["my_share_pt"] = eff_amount
            fields["shares"] = ""
        elif "amount" in data:
            corrected = policy.corrected_fields(row, eff_amount)
            if corrected is None:
                raise Invalid("others")
            fields |= corrected

    def _build_receipt_line(self, index, item, old_by_id):
        from falousi.prices import infer_unit

        line_id = item.id or f"l{index + 1}"
        prev = old_by_id.get(line_id, {})
        cat = self.core.category(item.category) if item.category else ""
        if cat != prev.get("category", ""):
            cat_src = "owner" if cat else ""
        else:
            cat_src = prev.get("category_source") or ("owner" if cat else "")
        if item.unit_pt is None:
            price_src = "none"
        elif item.unit_pt != prev.get("unit_pt") or not prev:
            price_src = "owner"
        else:
            price_src = prev.get("price_source") or "owner"
        qty = int(item.qty) if float(item.qty).is_integer() else item.qty
        line_unit = (
            "kg"
            if not float(item.qty).is_integer()
            else ("pcs" if qty != 1 else infer_unit(item.qty, item.unit or prev.get("unit", "")))
        )
        return {
            "id": line_id,
            "name": item.name,
            "original": item.original,
            "item_key": item.item_key or policy.normalize(item.original or item.name)[:80],
            "qty": qty,
            "unit": line_unit,
            "unit_pt": item.unit_pt,
            "pt": policy.line_pt({"qty": qty, "unit_pt": item.unit_pt}),
            "category": cat,
            "category_source": cat_src,
            "price_source": price_src,
        }

    def _build_receipt_v2(self, row, data):
        try:
            patch = ReceiptPatch.model_validate(data)
        except ValidationError as error:
            raise Invalid("receipt") from error
        old_raw = _parse_receipt(row.get("receipt"))
        old = policy.receipt_v2(old_raw) if old_raw else policy.receipt_v2({})
        old_by_id = {line["id"]: line for line in old["lines"]}
        lines = [self._build_receipt_line(index, item, old_by_id) for index, item in enumerate(patch.lines)]
        v2 = {
            "v": 2,
            "merchant": patch.merchant,
            "store_type": patch.store_type,
            "time": patch.time,
            "payment": patch.payment,
            "source": patch.source or old.get("source") or "",
            "lines": lines,
            "vat_pt": patch.vat_pt,
            "service_pt": patch.service_pt,
            "delivery_pt": patch.delivery_pt,
            "discount_pt": patch.discount_pt,
            "stated_total_pt": patch.stated_total_pt,
        }
        total_pt = policy.receipt_total(v2)
        v2["total_pt"] = total_pt
        has_priced = any(line.get("pt") is not None for line in lines)
        return v2, total_pt, has_priced, patch

    def _edit_receipt_and_merchant(self, data, row, fields):
        built_v2 = None
        if "merchant" in data:
            m = _text(data["merchant"], "merchant")
            fields["merchant"] = m
            fields["merchant_key"] = policy.merchant_key(m) if m else ""
        if "receipt" in data:
            raw_rec = data["receipt"]
            if raw_rec is None:
                fields["receipt"] = ""
            elif isinstance(raw_rec, dict):
                rec_in = dict(raw_rec)
                if "merchant" in fields:
                    rec_in["merchant"] = fields["merchant"]
                elif row.get("merchant") and "merchant" not in rec_in:
                    rec_in["merchant"] = row["merchant"]
                if "time" in fields:
                    rec_in["time"] = fields["time"]
                built_v2, _, _, _ = self._build_receipt_v2(row, rec_in)
                fields["receipt"] = json.dumps(built_v2, ensure_ascii=False)
                if built_v2.get("merchant") and "merchant" not in fields:
                    fields["merchant"] = built_v2["merchant"]
                    fields["merchant_key"] = policy.merchant_key(built_v2["merchant"])
            else:
                raise Invalid("receipt")
        elif "merchant" in fields and row.get("receipt"):
            existing = _parse_receipt(row.get("receipt"))
            if existing:
                existing["merchant"] = fields["merchant"]
                built_v2 = policy.receipt_v2(existing)
                fields["receipt"] = json.dumps(built_v2, ensure_ascii=False)
        return built_v2

    def edit_entry(self, row_key, *, body, now, **_):
        from falousi.audit import Audit

        data = self._body(body)
        row = self.store.get("transactions", row_key)
        if not row:
            return _empty(404)
        fields = self._edit_core_fields(data, row)
        self._edit_transfer_and_shares(data, row, fields)
        built_v2 = self._edit_receipt_and_merchant(data, row, fields)
        run_id = ""
        if fields:
            run_id = store_mod.time_key(dates.epoch_ms(now), uuid4().hex[:8])
            Audit(self.store).write(run_id, "transactions", row_key, "edit", fields, now)
            self.core.learn(row, fields, now)
        day = fields.get("date") or row["date"]
        cat = fields.get("category") if "category" in fields else row.get("category", "")
        eff_kind = fields.get("kind", row["kind"])
        eff_note = fields.get("note", row.get("note", ""))
        eff_amt = fields.get("amount_pt", row.get("amount_pt", 0))
        eff_merchant = (built_v2.get("merchant") if built_v2 else "") or fields.get("merchant", row.get("merchant", ""))
        eff_cat_src = "owner" if ("category" in fields or row.get("category_source") == "owner") else row.get("category_source", "")
        if built_v2:
            self.core.learn_prices(built_v2, day, row_key=row_key)
            if built_v2.get("merchant"):
                self.core.record_merchant(built_v2, day, category=cat, row_key=row_key, amount_pt=eff_amt, kind=eff_kind, note=eff_note, category_source=eff_cat_src)
        elif eff_merchant:
            self.core.record_merchant({"merchant": eff_merchant}, day, category=cat, row_key=row_key, amount_pt=eff_amt, kind=eff_kind, note=eff_note, category_source=eff_cat_src)
        rule_choice = data.get("merchant_rule")
        if rule_choice in ("always", "amount") and eff_merchant:
            self.core.set_merchant_rule(eff_merchant, rule_choice, amount_pt=eff_amt, category=cat, kind=eff_kind, note=eff_note, day=day, row_key=row_key)
        updated = self.store.get("transactions", row_key)
        view = entry_view(updated, self._names())
        rec = view.get("receipt")
        rec_total = rec.get("total_pt") if rec else None
        has_priced = bool(rec and any(ln.get("pt") is not None for ln in (rec.get("lines") or ())))
        mismatch = (rec_total - view["amount_pt"]) if (rec and (has_priced or rec_total) and rec_total != view["amount_pt"]) else 0
        out = {"ok": True, "entry": view, "receipt_total_pt": rec_total, "mismatch_pt": mismatch}
        if run_id:
            out["undo"] = {"run_id": run_id, "changes": 1}
        return _json(out)

    def patch_receipt(self, row_key, *, body, now, **_):
        from falousi.audit import Audit

        row = self.store.get("transactions", row_key)
        if not row or row.get("deleted"):
            return _empty(404)
        data = self._body(body)
        v2, total_pt, has_priced, patch = self._build_receipt_v2(row, data)
        is_sms = row.get("source") == "sms"
        if is_sms or not patch.sync_amount or not has_priced:
            fields = {}
        else:
            fields = policy.corrected_fields(row, total_pt)
            if fields is None:
                raise Invalid("others")
        fields["receipt"] = json.dumps(v2, ensure_ascii=False)
        if patch.merchant:
            fields["merchant"] = patch.merchant
            fields["merchant_key"] = policy.merchant_key(patch.merchant)
        if patch.time:
            fields["time"] = patch.time
        run_id = store_mod.time_key(dates.epoch_ms(now), uuid4().hex[:8])
        Audit(self.store).write(run_id, "transactions", row_key, "edit", fields, now)
        self.core.learn_prices(v2, row["date"], row_key=row_key)
        self.core.record_merchant(v2, row["date"], row.get("category", ""), row_key=row_key, category_source=row.get("category_source", ""))
        updated = self.store.get("transactions", row_key)
        stated = int(row["amount_pt"]) if (is_sms or not patch.sync_amount or not has_priced) else v2["stated_total_pt"]
        mismatch_pt = total_pt - stated if stated is not None and (has_priced or total_pt > 0) and total_pt != stated else 0
        return _json({"entry": entry_view(updated, self._names()), "mismatch_pt": mismatch_pt, "undo": {"run_id": run_id, "changes": 1}})

    def _bulk_delete_ids(self, audit, run_id, ids, now):
        seen, count = set(), 0
        for row_key in ids:
            row = self.store.get("transactions", row_key)
            if not row or row.get("deleted") or row_key in seen:
                continue
            group = row.get("group_id")
            targets = self.store.rows("transactions", f"group_id eq '{group}'") if group else [row]
            for target in targets:
                tk = target["RowKey"]
                if target.get("deleted") or tk in seen:
                    continue
                seen.add(tk)
                audit.write(run_id, "transactions", tk, "delete", {"deleted": True}, now)
                count += 1
        return count

    def _bulk_suggest_ids(self, audit, run_id, ids, now):
        """AI categorize: every chosen entry gets a fresh suggestion, whatever it had before."""
        seen, count = set(), 0
        for row_key in ids:
            row = self.store.get("transactions", row_key)
            if not row or row.get("deleted") or row_key in seen or row.get("kind") not in CATEGORY_KINDS:
                continue
            seen.add(row_key)
            suggested = self.core._call_suggest_category(row, now, force_ai=True)
            if suggested:
                audit.write(run_id, "transactions", row_key, "edit", {"category": self.core.category(suggested), "category_source": "ai"}, now)
                count += 1
        return count

    def _bulk_categorize_ids(self, audit, run_id, ids, canonical, now):
        seen, count = set(), 0
        for row_key in ids:
            row = self.store.get("transactions", row_key)
            if not row or row.get("deleted") or row_key in seen or row.get("kind") not in CATEGORY_KINDS:
                continue
            seen.add(row_key)
            audit.write(run_id, "transactions", row_key, "edit", {"category": canonical, "category_source": "owner"}, now)
            self.core.learn(row, {"category": canonical}, now)
            count += 1
        return count

    def bulk_entries(self, *, body, now, **_):
        from falousi.audit import Audit

        data = self._body(body)
        action = data.get("action")
        if action not in ("delete", "categorize"):
            raise Invalid("action")
        raw_ids = data.get("ids")
        if not isinstance(raw_ids, list) or not 1 <= len(raw_ids) <= 100 or not all(isinstance(x, str) and x.strip() for x in raw_ids):
            raise Invalid("ids")
        ids = [x.strip()[:64] for x in raw_ids]
        run_id = store_mod.time_key(dates.epoch_ms(now), uuid4().hex[:8])
        audit = Audit(self.store)
        if action == "delete":
            count = self._bulk_delete_ids(audit, run_id, ids, now)
        elif "category" not in data:
            count = self._bulk_suggest_ids(audit, run_id, ids, now)
        else:
            cat_raw = _text(data.get("category"), "category", policy.CATEGORY_MAX, required=True)
            canonical = self.core.category(cat_raw)
            count = self._bulk_categorize_ids(audit, run_id, ids, canonical, now)
        return _json({"ok": True, "count": count, "undo": {"run_id": run_id, "changes": count} if count else None})

    def delete_entry(self, row_key, **_):
        removed = self.core.delete_entry(row_key)
        if not removed:
            return _empty(404)
        return _json({"ok": True, "removed": removed})

    def restore_entry(self, row_key, **_):
        restored = self.core.restore_entry(row_key)
        if not restored:
            return _empty(404)
        return _json({"ok": True, "restored": restored})

    # Import (history from other apps). The file stays in memory for this call only; rows go back to the screen.

    def _account_names(self):
        accounts = [row for row in self.core.read_accounts() if not row.get("archived")]
        return {policy.normalize(row["name"]) or row["name"]: row["RowKey"] for row in accounts}

    def import_file(self, *, query, body, now, **_):
        """Reads a CSV or .xlsx, proposes a column mapping (or applies the owner's), and returns rows to check."""
        try:
            header, rows, cut = imports.split_header(imports.read_table(body))
        except imports.Unreadable as error:
            raise Invalid(str(error)) from error
        guessed = False
        if query.get("mapping"):
            from falousi import readers

            try:
                mapping = imports.check_mapping(readers.ColumnMapping.model_validate_json(query["mapping"]), len(header))
            except ValueError as error:  # pydantic's ValidationError is a ValueError
                raise Invalid("mapping") from error
        else:
            mapping = None
            if self.read_mapping and not usage.over_cap(self.store, now):
                mapping = self.read_mapping(header, rows[: imports.SAMPLE_ROWS])
                try:
                    mapping = mapping and imports.check_mapping(mapping, len(header))
                except ValueError:
                    mapping = None
            guessed = mapping is not None
            mapping = mapping or imports.empty_mapping()
        today = date.fromisoformat(dates.local_date(now))
        found, skipped = [], []
        if mapping.date is not None and (mapping.amount, mapping.debit, mapping.credit) != (None, None, None):
            found, skipped = imports.apply_mapping(rows, mapping, today, self._account_names(), self.core.default_account())
        examples = [next((row[index] for row in rows if row[index].strip()), "")[:40] for index in range(len(header))]
        return _json({
            "columns": header,
            "examples": examples,
            "choices": imports.column_choices(rows),
            "mapping": mapping.model_dump(),
            "guessed": guessed,
            "rows": self.core.mark_duplicates(found),
            "skipped": skipped,
            "cut": cut,
        })

    def import_sms(self, *, body, now, **_):
        """Reads up to SMS_PER_REQUEST messages of a pasted pile from `start`; the screen asks again for the next part."""
        if not self.read_sms:
            return _empty(404)
        data = self._body(body)
        texts, repeats = imports.split_sms(_text(data.get("text", ""), "text", imports.MAX_FILE_BYTES))
        start = data.get("start", 0)
        if not isinstance(start, int) or isinstance(start, bool) or start < 0:
            raise Invalid("start")
        total = min(len(texts), imports.MAX_SMS)
        part = texts[start : min(start + imports.SMS_PER_REQUEST, total)]
        today = date.fromisoformat(dates.local_date(now))
        rows, skipped, unread = imports.read_sms_pile(self.core, part, self.read_sms, today, lambda: usage.over_cap(self.store, now))
        for each in [*rows, *skipped]:
            each["line"] += start
        end = start + len(part) - unread
        return _json({
            "rows": self.core.mark_duplicates(rows),
            "skipped": skipped,
            "total": total,
            "cut": len(texts) - total,
            "repeats": repeats,
            "next": end if end < total and not unread else None,
            "unread": total - end if unread else 0,
        })

    def _import_row(self, data, source, accounts, today):
        """Every field again, as if typed: the screen sends back what it was shown, but it is still outside input."""
        if not isinstance(data, dict):
            raise Invalid("rows")
        kind = data.get("kind")
        if kind not in IMPORT_KINDS:
            raise Invalid("kind")
        amount = data.get("amount_pt")
        cap = imports.MAX_SPENDING_PT if kind in ("free", "refund") else policy.MAX_STORED_PT
        if not isinstance(amount, int) or isinstance(amount, bool) or not 0 < amount <= cap:
            raise Invalid("amount")
        try:
            day = date.fromisoformat(_date(data.get("date")))
        except ValueError as error:
            raise Invalid("date") from error
        if not imports.OLDEST <= day <= today:
            raise Invalid("date")
        account = data.get("account")
        to_account = data.get("to_account") or ""
        if account not in accounts or (to_account and to_account not in accounts):
            raise Invalid("account")
        if (kind == "transfer") != bool(to_account) or to_account == account:
            raise Invalid("to_account")
        return {
            "date": day.isoformat(),
            "amount_pt": amount,
            "kind": kind,
            "note": _text(data.get("note", ""), "note"),
            "category": _text(data.get("category", ""), "category", policy.CATEGORY_MAX) if kind in ("free", "refund") else "",
            "account": account,
            "to_account": to_account,
            "raw_text": self._sms_raw_text(data.get("raw_text", "")) if source == "sms" else "",
        }

    def save_import(self, *, body, now, **_):
        data = self._body(body)
        source = IMPORT_SOURCES.get(data.get("source"))
        rows = data.get("rows")
        if not source or not isinstance(rows, list) or not 0 < len(rows) <= imports.MAX_ROWS:
            raise Invalid("rows")
        self.core._config()
        accounts = {row["RowKey"] for row in self.store.rows("accounts")}
        today = date.fromisoformat(dates.local_date(now))
        checked = [self._import_row(row, source, accounts, today) for row in rows]
        # The screen sends one id per preview, so pressing Import again after a failure finishes the same batch.
        import_id = data.get("import_id")
        if import_id is not None and not (isinstance(import_id, str) and IMPORT_ID.fullmatch(import_id)):
            raise Invalid("import_id")
        return _json(self.core.save_import(checked, source, now, import_id))

    def import_history(self, **_):
        return _json({"imports": self.core.imports()})

    def undo_import(self, import_id, **_):
        return _json({"ok": True, "removed": self.core.undo_import(import_id)})

    # Planner

    def _money(self):
        rows = self.store.rows("transactions", "deleted eq false")
        trades = [row for row in self.store.rows("trades") if not row.get("deleted")]
        return planner.money_now(self.core.read_accounts(), rows, self.store.rows("valuations"), trades)

    def planner_view(self, *, query, now, **_):
        month = _month(query.get("month") or dates.current_month(now))
        mode = self.core.mode()
        is_income = mode == "income"
        if not is_income:
            self.core.budget(month)
        plans = self.store.rows("plans")
        plan = next((row for row in plans if row["RowKey"] == month), {}) if not is_income else {}
        splits = self.core.splits()
        goals = [planner.goal_view(goal, plans, month, splits) for goal in self.store.rows("goals")]
        goals.sort(key=lambda goal: (goal["status"] != "active", goal["priority"]))
        money = self._money()
        income = plan.get("income_pt", 0)
        spoken_for = plan.get("free_pt", 0) + plan.get("fixed_pt", 0)
        monthly_saving = 0 if is_income else income - spoken_for
        goals_left = sum(goal["left_pt"] for goal in goals if goal["status"] == "active")
        today = now.astimezone(dates.TZ).date()
        paths = [
            planner.path_figures(path, money, monthly_saving, goals_left, today) for path in self.store.rows("paths")
        ]
        return _json(
            {
                "month": month,
                "plan": None
                if is_income
                else {
                    "income_pt": income,
                    "free_pt": plan.get("free_pt", 0),
                    "fixed_pt": plan.get("fixed_pt", 0),
                    "invest_pt": plan.get("invest_pt", 0),
                    "safety_pt": plan.get("safety_pt", 0),
                    "goal_allocations": planner.allocations(plan),
                },
                "goals": goals,
                "paths": paths,
                "money": money,
                "monthly_saving_pt": monthly_saving,
                "goals_left_pt": goals_left,
                "budget_mode": mode,
                "unsplit": [self._unsplit_view(row, now) for row in self.core.unsplit_income(now)],
                "splits": [self._split_view(row) for row in sorted(splits, key=lambda row: row["created_utc"], reverse=True)[:SPLITS_SHOWN]],
            }
        )

    def _unsplit_view(self, row, now):
        waiting = proposals.open_splits(self.store, row["RowKey"])
        return {
            "id": row["RowKey"],
            "date": row["date"],
            "amount_pt": row["amount_pt"],
            "note": row.get("note", ""),
            "prefill": self.core.split_prefill(row["amount_pt"], now),
            "proposal": waiting[0]["RowKey"] if waiting else None,
        }

    @staticmethod
    def _split_view(row):
        return {"id": row["RowKey"], "date": row["date"], "income_pt": row["income_pt"], "unassigned_pt": row["unassigned_pt"], "source": row.get("source", ""), "goals": json.loads(row["goals"])} | {
            f"{name}_pt": row[f"{name}_pt"] for name in planner.SPLIT_BUCKETS
        }

    def suggest_budget_view(self, *, body, now, **_):
        data = self._body(body)
        income_pt = _pt(data.get("income"), "income")
        config = self.core._config(create=False)
        mode = data.get("mode") or config.get("budget_mode", "monthly")
        if mode not in ("monthly", "income"):
            raise Invalid("mode")
        note = _text(data.get("note") or "", "note", 400)
        lang = "en" if data.get("lang") == "en" else "ar"
        if usage.over_cap(self.store, now):
            return _json({"error": "ai_cap"}, 429)
        splits = self.core.splits()
        ctx = planner.budget_calculator_context(self.store, income_pt, mode, now, note=note, splits=splits)
        raw = self.suggest_budget(ctx, lang=lang) if self.suggest_budget else None
        if raw is None:
            return _json({"error": "unavailable"}, 503)
        norm = planner.normalize_budget_suggestion(raw, income_pt, ctx["goals"])
        return _json({"ok": True, "income_pt": income_pt} | norm)

    def split_income(self, income_key, *, body, now, **_):
        """The owner's own split of one income, typed in the Planner. Amounts in pounds, like the monthly split."""
        data = self._body(body)
        goals = {key: _pt(value, "goal", 0) for key, value in (data.get("goals") or {}).items()}
        split = {name: _pt(data.get(name, 0), name, 0) for name in planner.SPLIT_BUCKETS} | {"goals": {key: pt for key, pt in goals.items() if pt}}
        try:
            row = self.core.save_allocation(income_key, split, "manual", now)
        except ValueError as error:
            raise Invalid(str(error)) from error
        for waiting in proposals.open_splits(self.store, income_key):
            self.store.merge("proposals", waiting["RowKey"], {"status": "rejected"})
        return _json(self._split_view(row))

    def add_goal(self, *, body, **_):
        data = self._body(body)
        goal_id = uuid4().hex[:8]
        self.store.merge(
            "goals",
            goal_id,
            {
                "name": _text(data.get("name"), "name", 60, True),
                "price_pt": _pt(data.get("price")),
                "priority": int(data.get("priority") or 0),
                "status": "active",
            },
        )
        return _json({"id": goal_id})

    def edit_goal(self, goal_id, *, body, **_):
        data = self._body(body)
        fields = {}
        if "name" in data:
            fields["name"] = _text(data["name"], "name", 60, True)
        if "price" in data:
            fields["price_pt"] = _pt(data["price"])
        if "priority" in data:
            fields["priority"] = int(data["priority"])
        if "status" in data:
            if data["status"] not in ("active", "bought", "dropped"):
                raise Invalid("status")
            fields["status"] = data["status"]
        if not self.store.get("goals", goal_id):
            return _empty(404)
        self.store.merge("goals", goal_id, fields)
        return _json({"ok": True})

    def delete_goal(self, goal_id, **_):
        if not self.store.get("goals", goal_id):
            return _empty(404)
        self.store.merge("goals", goal_id, {"status": "dropped"})
        return _json({"ok": True})

    def save_plan(self, month, *, body, now, **_):
        data = self._body(body)
        _month(month)
        known = {goal["RowKey"] for goal in self.store.rows("goals")}
        allocation = {
            key: _pt(value, "allocation", 0) for key, value in (data.get("goal_allocations") or {}).items() if key in known
        }
        fields = {
            "goal_allocations": json.dumps(allocation),
            "income_pt": _pt(data.get("income", 0), "income", 0),
            "free_pt": _pt(data.get("free", 0), "free", 0),
            "fixed_pt": _pt(data.get("fixed", 0), "fixed", 0),
            "invest_pt": _pt(data.get("invest", 0), "invest", 0),
            "safety_pt": _pt(data.get("safety", 0), "safety", 0),
        }
        self.store.merge("plans", month, fields)
        if month == dates.current_month(now):
            self.store.merge("state", "config", {"monthly_budget_pt": fields["free_pt"]})
        return _json({"ok": True})

    def _path_fields(self, data):
        fields = {}
        if "name" in data:
            fields["name"] = _text(data["name"], "name", 60, True)
        if "income_end_date" in data:
            fields["income_end_date"] = _date(data["income_end_date"]) if data["income_end_date"] else ""
        if "monthly_cost" in data:
            fields["monthly_cost_pt"] = _pt(data["monthly_cost"], "monthly_cost", 0)
        if "upfront_cost" in data:
            fields["upfront_cost_pt"] = _pt(data["upfront_cost"], "upfront_cost", 0)
        if "months" in data:
            fields["months"] = max(0, int(data["months"]))
        if "notes" in data:
            fields["notes"] = _text(data["notes"], "notes", 400)
        return fields

    def add_path(self, *, body, **_):
        fields = self._path_fields(self._body(body))
        if "name" not in fields:
            raise Invalid("name")
        path_id = uuid4().hex[:8]
        self.store.merge("paths", path_id, fields)
        return _json({"id": path_id})

    def edit_path(self, path_id, *, body, **_):
        if not self.store.get("paths", path_id):
            return _empty(404)
        self.store.merge("paths", path_id, self._path_fields(self._body(body)))
        return _json({"ok": True})

    def delete_path(self, path_id, **_):
        if self.store.get("paths", path_id):
            self.store.delete("paths", path_id)
        return _json({"ok": True})

    # Settings

    def _account_views(self, rows=None, valuations=None, trades=None):
        accounts = self.core.read_accounts()
        tx_rows = self.store.rows("transactions", "deleted eq false") if rows is None else rows
        vals = self.store.rows("valuations") if valuations is None else valuations
        live_trades = [row for row in self.store.rows("trades") if not row.get("deleted")] if trades is None else trades
        balances = policy.account_balances(accounts, tx_rows)
        inv_values = planner.account_investment_values(accounts, tx_rows, vals, live_trades)
        views = []
        for row in accounts:
            key = row["RowKey"]
            is_inv = row["type"] == "investment"
            inv_info = inv_values.get(key) if is_inv else None
            has_val = inv_info is not None and inv_info["source"] in ("valuation", "cost")
            balance_pt = inv_info["value_pt"] if (is_inv and has_val) else (0 if is_inv else balances[key])
            views.append(
                {
                    "id": key,
                    "name": row["name"],
                    "type": row["type"],
                    "is_default": row.get("is_default", False),
                    "opening_balance_pt": row.get("opening_balance_pt", 0),
                    "archived": row.get("archived", False),
                    "liquid": not is_inv,
                    "has_valuation": has_val if is_inv else True,
                    "at_cost": bool(inv_info["at_cost"]) if (is_inv and has_val) else False,
                    "value_pt": inv_info["value_pt"] if (is_inv and has_val) else (None if is_inv else balances[key]),
                    "as_of": inv_info.get("as_of", "") if (is_inv and has_val) else "",
                    "balance_pt": balance_pt,
                }
            )
        return views

    def settings(self, *, now, **_):
        config = self.core._config(create=False)
        mode = config.get("budget_mode", "monthly")
        return _json(
            {
                "budget_pt": None if mode == "income" else self.core.budget(dates.current_month(now)),
                "budget_mode": mode,
                "pool_start": config.get("pool_start", ""),
                "pace_start": config.get("pace_start", ""),
                "pool_opening_pt": config.get("pool_opening_pt", 0),
                "profile": config.get("profile", ""),
                "sms_notify": self.core.sms_notify_mode(),
                "cat_confidence_threshold": float(config.get("cat_confidence_threshold") or 0.70),
                "cat_max_auto_split": int(config.get("cat_max_auto_split") or 15),
                "cat_rule_suggest_min": int(config.get("cat_rule_suggest_min") or 3),
                "accounts": self._account_views(),
                "categories": self.core.category_stats(),
            }
        )

    def _save_categorizer_guardrails(self, data):
        patch = {}
        if "cat_confidence_threshold" in data:
            try:
                val = float(data["cat_confidence_threshold"])
            except (TypeError, ValueError) as err:
                raise Invalid("cat_confidence_threshold") from err
            if not 0.1 <= val <= 0.99:
                raise Invalid("cat_confidence_threshold")
            patch["cat_confidence_threshold"] = round(val, 2)
        if "cat_max_auto_split" in data:
            try:
                val = int(data["cat_max_auto_split"])
            except (TypeError, ValueError) as err:
                raise Invalid("cat_max_auto_split") from err
            if not 1 <= val <= 100:
                raise Invalid("cat_max_auto_split")
            patch["cat_max_auto_split"] = val
        if "cat_rule_suggest_min" in data:
            try:
                val = int(data["cat_rule_suggest_min"])
            except (TypeError, ValueError) as err:
                raise Invalid("cat_rule_suggest_min") from err
            if not 2 <= val <= 20:
                raise Invalid("cat_rule_suggest_min")
            patch["cat_rule_suggest_min"] = val
        if patch:
            self.store.merge("state", "config", patch)

    def save_settings(self, *, body, now, **_):
        data = self._body(body)
        self.core._config()
        if "budget" in data:
            amount = _pt(data["budget"], "budget")
            self.store.merge("plans", dates.current_month(now), {"free_pt": amount})
            self.store.merge("state", "config", {"monthly_budget_pt": amount})
        if "profile" in data:
            self.store.merge("state", "config", {"profile": _text(data["profile"], "profile", 4000)})
        if "budget_mode" in data:
            if data["budget_mode"] not in ("monthly", "income"):
                raise Invalid("budget_mode")
            self.core.set_mode(data["budget_mode"], now)
        if "sms_notify" in data:
            if data["sms_notify"] not in ("all", "confirm", "off"):
                raise Invalid("sms_notify")
            self.store.merge("state", "config", {"sms_notify": data["sms_notify"]})
        if "pace_start" in data:
            raw_ps = data["pace_start"]
            if not raw_ps:
                ps = ""
            else:
                ps = _date(raw_ps)
                try:
                    date.fromisoformat(ps)
                except ValueError as err:
                    raise Invalid("pace_start") from err
            self.store.merge("state", "config", {"pace_start": ps})
        self._save_categorizer_guardrails(data)
        return _json({"ok": True})

    def set_pool_start(self, *, body, now, **_):
        data = self._body(body)
        amount_pt = _pt(data.get("amount"), "amount", 0)
        pool = self.core.set_pool_opening(amount_pt, now)
        return _json({"ok": True, "pool_opening_pt": amount_pt, "budget_pt": pool.budget_pt, "remaining_pt": pool.remaining_pt})

    def backup_json(self, *, now, **_):
        filename = f"falousi-backup-{dates.local_date(now)}.json.gz"
        # Sent as binary attachment so trace output records size only, never financial backup rows.
        from falousi import export

        return Response(
            200,
            export.dump(self.store, now=now),
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
            content_type="application/octet-stream",
        )

    def send_backup(self, *, now, **_):
        result = self.core.send_backup(now)
        if not result["ok"]:
            status = 413 if result.get("reason") == "too_large" else 502
            return _json({"ok": False, "error": result.get("error") or result.get("reason", "failed"), "reply": result.get("reply", "")}, status)
        return _json({"ok": True, "file": result["file"], "bytes": result["bytes"]})

    def restore_backup(self, *, body, **_):
        if not body or len(body) > 50 * 1024 * 1024:
            raise Invalid("backup")
        if not self.core.is_empty_for_restore():
            raise Invalid("storage is not empty")
        from falousi import export

        try:
            restored = self.core.restore_backup(body, force=True)
        except export.BackupError as error:
            raise Invalid(str(error)) from error
        running = export.exported_settings()
        diff_settings = [
            {"key": key, "backup": value, "current": running.get(key, "")}
            for key, value in sorted((restored.get("settings") or {}).items())
            if running.get(key, "") != value
        ]
        return _json({"ok": True, "counts": restored["counts"], "app_version": restored.get("app_version", ""), "diff_settings": diff_settings})

    def reset_all(self, *, body, **_):
        data = self._body(body)
        if str(data.get("confirm") or "").strip().upper() != "RESET":
            raise Invalid("confirm")
        self.core.wipe()
        if self.traces:
            self.traces.wipe()
        return _json({"ok": True})

    def add_account(self, *, body, **_):
        data = self._body(body)
        kind = data.get("type", "cash")
        if kind not in ("cash", "bank", "wallet", "investment"):
            raise Invalid("type")
        self.core._config()
        account_id = uuid4().hex[:8]
        self.store.merge(
            "accounts",
            account_id,
            {
                "name": _text(data.get("name"), "name", 40, True),
                "type": kind,
                "is_default": False,
                "opening_balance_pt": _pt(data.get("opening_balance", 0), "opening_balance", 0),
                "archived": False,
            },
        )
        return _json({"id": account_id})

    def edit_account(self, account_id, *, body, **_):
        data = self._body(body)
        self.core._config()
        if not self.store.get("accounts", account_id):
            return _empty(404)
        fields = {}
        if "name" in data:
            fields["name"] = _text(data["name"], "name", 40, True)
        if "opening_balance" in data:
            fields["opening_balance_pt"] = _pt(data["opening_balance"], "opening_balance", 0)
        if "archived" in data:
            fields["archived"] = bool(data["archived"])
        if data.get("is_default"):
            for row in self.store.rows("accounts"):
                self.store.merge("accounts", row["RowKey"], {"is_default": row["RowKey"] == account_id})
        self.store.merge("accounts", account_id, fields)
        return _json({"ok": True})

    def create_category(self, *, body, now, **_):
        from falousi import taxonomy

        data = self._body(body)
        parent_id = _text(data.get("parent_id", ""), "parent_id", 80)
        name_en = _text(data.get("name_en", ""), "name_en", policy.CATEGORY_PART)
        name_ar = _text(data.get("name_ar", ""), "name_ar", policy.CATEGORY_PART)
        if not (name_en or name_ar):
            raise Invalid("name")
        limit = data.get("limit")
        limit_pt = _pt(limit, "limit", 0) if limit else 0
        audit, run_id = self._category_run(now)
        try:
            node = taxonomy.create_node(
                self.store, audit, run_id, parent_id, name_en or name_ar, name_ar or name_en, now,
                pinned=bool(data.get("pinned", False)),
                description=_text(data.get("description", ""), "description", 240),
                limit_pt=limit_pt,
            )
        except ValueError as err:
            raise Invalid(str(err)) from err
        return _json({"ok": True, "category": node, "undo": {"run_id": run_id, "changes": 1}})

    def edit_category(self, key, *, body, now=None, **_):
        from falousi import taxonomy

        data = self._body(body)
        raw_key = unquote(key)
        nodes = taxonomy.load_nodes(self.store)
        node = taxonomy.resolve_node(nodes, raw_key)
        target_key = node["id"] if node else raw_key
        if not self.store.get("categories", target_key):
            return _empty(404)
        if not any(k in data for k in ("name_en", "name_ar", "parent_id", "pinned", "description")):
            limit = data.get("limit")
            self.store.merge("categories", target_key, {"limit_pt": _pt(limit, "limit", 0) if limit else 0})
            return _json({"ok": True, "category": taxonomy.load_nodes(self.store).get(target_key)})
        eff_now = now or datetime.now(dates.TZ)
        audit, run_id = self._category_run(eff_now)
        try:
            if "parent_id" in data:
                taxonomy.move_node(self.store, audit, run_id, target_key, _text(data.get("parent_id") or "", "parent_id", 80), pinned=data.get("pinned"), now=eff_now)
            limit = data.get("limit")
            updated = taxonomy.rename_node(
                self.store, audit, run_id, target_key,
                name_en=_text(data["name_en"], "name_en", policy.CATEGORY_PART) if "name_en" in data else None,
                name_ar=_text(data["name_ar"], "name_ar", policy.CATEGORY_PART) if "name_ar" in data else None,
                description=_text(data["description"], "description", 240) if "description" in data else None,
                pinned=bool(data["pinned"]) if "pinned" in data and "parent_id" not in data else None,
                limit_pt=(_pt(limit, "limit", 0) if limit else 0) if "limit" in data else None,
                now=eff_now,
            )
        except ValueError as err:
            raise Invalid(str(err)) from err
        return _json({"ok": True, "category": updated, "undo": {"run_id": run_id, "changes": 1}})

    def categories_tree(self, **_):
        txs = self.store.rows("transactions", "deleted eq false")
        needs_review_count = sum(1 for r in txs if r.get("kind") in CATEGORY_KINDS and r.get("category_needs_review"))
        open_props = [p for p in self.store.rows("proposals", "status eq 'open'") if p.get("type") in ("cat_split", "cat_rule_suggest")]
        return _json({
            "categories": self.core.category_stats(),
            "needs_review_count": needs_review_count,
            "open_proposals_count": len(open_props),
        })

    def _category_source(self, label):
        key = self.core.category_key_of(_text(label, "category", policy.CATEGORY_MAX, required=True))
        if not self.store.get("categories", key):
            raise Invalid("category")
        return key

    def _category_run(self, now):
        from falousi.audit import Audit

        return Audit(self.store), store_mod.time_key(dates.epoch_ms(now), uuid4().hex[:8])

    def move_category(self, *, body, now, **_):
        """Rename, move or merge: the category and everything under it go to the new path."""
        from falousi import taxonomy

        data = self._body(body)
        source = self._category_source(data.get("from"))
        target = policy.category_path(_text(data.get("to"), "to", policy.CATEGORY_MAX, required=True))
        nodes = taxonomy.load_nodes(self.store)
        src_node = nodes.get(source)
        src_key = policy.category_key(src_node["canonical"]) if src_node else source
        if not policy.category_key(target) or policy.category_key(target) == src_key or policy.in_category(target, src_key):
            raise Invalid("to")
        audit, run_id = self._category_run(now)
        moved, into = self.core.merge_category(audit, run_id, source, target, now)
        return _json({"ok": True, "moved": moved, "into": into, "undo": {"run_id": run_id, "changes": 1}})

    def delete_category(self, *, body, now, **_):
        data = self._body(body)
        source = self._category_source(data.get("path"))
        audit, run_id = self._category_run(now)
        moved = self.core.delete_category(audit, run_id, source, now)
        return _json({"ok": True, "moved": moved, "undo": {"run_id": run_id, "changes": 1}})

    def tidy_categories(self, *, now, **_):
        return _json({"proposals": self.core.tidy_proposals(now)})

    def preview_category_command(self, *, body, now, **_):
        from falousi import categorizer

        data = self._body(body)
        instruction = _text(data.get("instruction"), "instruction", 400, True)
        try:
            return _json(categorizer.preview_category_command(self.core, instruction, now=now))
        except ValidationError as err:
            raise Invalid("command") from err

    def apply_category_command(self, *, body, now, **_):
        from falousi import categorizer

        data = self._body(body)
        ops = data.get("operations")
        if not isinstance(ops, list) or not ops:
            raise Invalid("operations")
        try:
            return _json(categorizer.apply_category_command(self.core, ops, now=now))
        except (ValidationError, ValueError) as err:
            raise Invalid("operations") from err

    def rebuild_categories(self, *, body, now, **_):
        from falousi import categorizer

        data = self._body(body)
        raw_month = data.get("month") or "all"
        month = "all" if raw_month == "all" else _month(raw_month)
        dry_run = bool(data.get("dry_run", True))
        include_owner = bool(data.get("include_owner", False))
        rows = self.store.rows("transactions", "deleted eq false") if month == "all" else self.core.month_rows(month)
        targets = [r for r in rows if r.get("kind") in CATEGORY_KINDS]
        return _json(categorizer.categorize_batch(self.core, targets, now=now, dry_run=dry_run, include_owner=include_owner, force_ai=True))

    def categories_review(self, **_):
        from falousi import taxonomy

        nodes = taxonomy.load_nodes(self.store)
        txs = [
            r for r in self.store.rows("transactions", "deleted eq false")
            if r.get("kind") in CATEGORY_KINDS and r.get("category_needs_review")
        ]
        entries = [entry_view(r, self._names()) for r in sorted(txs, key=_entry_sort_key, reverse=True)]
        open_props = [
            {"id": p["RowKey"], "type": p["type"], "payload": json.loads(p["payload"]), "reason": p["reason"], "created_utc": p.get("created_utc", "")}
            for p in self.store.rows("proposals", "status eq 'open'")
            if p.get("type") in ("cat_split", "cat_rule_suggest")
        ]
        return _json({"entries": entries, "proposals": open_props, "categories": list(nodes.values())})

    def resolve_category_review(self, row_key, *, body, now, **_):
        from falousi import catrules, taxonomy
        from falousi.audit import Audit

        row = self.store.get("transactions", row_key)
        if not row or row.get("deleted"):
            return _empty(404)
        data = self._body(body)
        nodes = taxonomy.load_nodes(self.store)
        cat_id = _text(data.get("category_id", ""), "category_id", 80)
        cat_label = _text(data.get("category", ""), "category", policy.CATEGORY_MAX)
        node = nodes.get(cat_id) if cat_id else None
        if not node and cat_label:
            node = taxonomy.ensure_path(self.store, cat_label, now)
        if not node:
            raise Invalid("category")
        run_id = store_mod.time_key(dates.epoch_ms(now), uuid4().hex[:8])
        patch = {
            "category_id": node["id"],
            "category": node["canonical"],
            "category_source": "owner",
            "category_confidence": 1.0,
            "category_needs_review": False,
        }
        Audit(self.store).write(run_id, "transactions", row_key, "resolve_review", patch, now)
        self.core.learn(row, {"category": node["canonical"]}, now)
        rule_created = None
        if data.get("save_rule"):
            pattern = _text(data.get("pattern") or row.get("merchant") or row.get("note") or "", "pattern", 120, True)
            match_type = data.get("match_type") or ("merchant" if row.get("merchant") else "keyword")
            validated = catrules.CategoryRuleInput.model_validate({
                "name": f"{pattern} → {node['name_en']}",
                "match_type": match_type,
                "pattern": pattern,
                "scope": data.get("scope") or "exact",
                "target_category_id": node["id"],
                "priority": int(data.get("priority") or 50),
            })
            rid = f"cr_{uuid4().hex[:8]}"
            self.store.merge("catrules", rid, validated.model_dump() | {"created_utc": now.isoformat(), "hits": 1})
            rule_created = self._catrule_view(self.store.get("catrules", rid), taxonomy.load_nodes(self.store))
        updated = self.store.get("transactions", row_key)
        return _json({"ok": True, "entry": entry_view(updated, self._names()), "rule": rule_created, "undo": {"run_id": run_id, "changes": 1}})

    @staticmethod
    def _catrule_view(row, nodes=None):
        nid = row.get("target_category_id") or ""
        node = (nodes or {}).get(nid) or {}
        return {
            "id": row["RowKey"],
            "name": row.get("name") or row.get("pattern") or "",
            "match_type": row.get("match_type") or "keyword",
            "pattern": row.get("pattern") or "",
            "scope": row.get("scope") or "exact",
            "target_category_id": nid,
            "target_path": node.get("canonical") or nid,
            "target_path_en": node.get("canonical_en") or node.get("canonical") or nid,
            "priority": int(row.get("priority") or 100),
            "min_amount_pt": row.get("min_amount_pt"),
            "max_amount_pt": row.get("max_amount_pt"),
            "kind_filter": row.get("kind_filter") or "",
            "enabled": bool(row.get("enabled", True)),
            "hits": int(row.get("hits") or 0),
        }

    def list_catrules(self, **_):
        from falousi import taxonomy

        nodes = taxonomy.load_nodes(self.store)
        rows = sorted(self.store.rows("catrules"), key=lambda r: (int(r.get("priority") or 100), r.get("name", "")))
        return _json({"rules": [self._catrule_view(r, nodes) for r in rows]})

    def create_catrule(self, *, body, now, **_):
        from falousi import catrules, taxonomy

        data = self._body(body)
        try:
            validated = catrules.CategoryRuleInput.model_validate(data)
        except ValidationError as err:
            raise Invalid("rule") from err
        nodes = taxonomy.load_nodes(self.store)
        if validated.target_category_id not in nodes:
            raise Invalid("target_category_id")
        rid = f"cr_{uuid4().hex[:8]}"
        self.store.merge("catrules", rid, validated.model_dump() | {"created_utc": now.isoformat(), "hits": 0})
        return _json({"ok": True, "rule": self._catrule_view(self.store.get("catrules", rid), nodes)})

    def patch_catrule(self, rule_id, *, body, **_):
        from falousi import catrules, taxonomy

        row = self.store.get("catrules", rule_id)
        if not row:
            return _empty(404)
        merged = {k: row[k] for k in ("name", "match_type", "pattern", "scope", "target_category_id", "priority", "min_amount_pt", "max_amount_pt", "kind_filter", "enabled") if k in row} | self._body(body)
        try:
            validated = catrules.CategoryRuleInput.model_validate(merged)
        except ValidationError as err:
            raise Invalid("rule") from err
        nodes = taxonomy.load_nodes(self.store)
        if validated.target_category_id not in nodes:
            raise Invalid("target_category_id")
        self.store.merge("catrules", rule_id, validated.model_dump())
        return _json({"ok": True, "rule": self._catrule_view(self.store.get("catrules", rule_id), nodes)})

    def delete_catrule(self, rule_id, **_):
        if not self.store.get("catrules", rule_id):
            return _empty(404)
        self.store.delete("catrules", rule_id)
        return _json({"ok": True})

    def test_catrule(self, *, body, **_):
        from falousi import catrules

        data = self._body(body)
        try:
            validated = catrules.CategoryRuleInput.model_validate(data)
        except ValidationError as err:
            raise Invalid("rule") from err
        txs = self.store.rows("transactions", "deleted eq false")
        merchants = self.store.rows("merchants") if "merchants" in store_mod.PARTITIONS else ()
        matches = catrules.test_rule_against_rows(validated.model_dump(), txs, merchants=merchants)
        return _json({"count": len(matches), "sample": [entry_view(r, self._names()) for r in matches[:15]]})

    # What the AI learned: the owner's corrections (lessons) and the agent's notes, so the memory can be checked.

    def learned(self, **_):
        lessons = sorted(self.store.rows("lessons"), key=lambda row: row.get("updated_utc", ""), reverse=True)
        return _json(
            {
                "lessons": [
                    {"key": row["RowKey"], "was": row.get("was", ""), "note": row["note"], "category": row.get("category", ""), "kind": row["kind"], "count": row.get("count", 1)}
                    for row in lessons
                ],
                "notes": [{"id": row["RowKey"], "text": row["text"]} for row in self.store.rows("agentnotes")],
            }
        )

    def delete_lesson(self, key, **_):
        self.core.forget_lesson(key)
        return _json({"ok": True})

    @staticmethod
    def _merchant_view(row):
        return {
            "key": row["RowKey"],
            "name": row.get("name") or row["RowKey"],
            "store_type": row.get("store_type", ""),
            "category": row.get("category", ""),
            "rule_mode": row.get("rule_mode") or "auto",
            "default_kind": row.get("default_kind", ""),
            "default_note": row.get("default_note", ""),
            "aliases": policy.merchant_aliases(row),
            "amount_rules": policy.merchant_amount_rules(row),
            "count": int(row.get("count") or 0),
            "last_date": row.get("last_date", ""),
        }

    def merchants_list(self, **_):
        rows = sorted(
            self.store.rows("merchants"),
            key=lambda r: (-(int(r.get("count") or 0)), r.get("name", "")),
        )
        return _json({"merchants": [self._merchant_view(r) for r in rows]})

    def _build_merchant_patch(self, data):
        patch = {}
        if "rule_mode" in data:
            mode = str(data["rule_mode"] or "auto")
            if mode not in policy.MERCHANT_RULE_MODES:
                raise Invalid("rule_mode")
            patch["rule_mode"] = mode
        if "category" in data:
            cat = _text(data["category"] or "", "category", policy.CATEGORY_MAX)
            patch["category"] = self.core.category(cat) if cat else ""
        if "default_kind" in data:
            dk = str(data["default_kind"] or "")
            if dk and dk not in ("free", "fixed"):
                raise Invalid("default_kind")
            patch["default_kind"] = dk
        if "default_note" in data:
            patch["default_note"] = _text(data["default_note"] or "", "default_note", 80)
        if "name" in data:
            patch["name"] = _text(data["name"], "name", 80, True)
        if "aliases" in data and isinstance(data["aliases"], list):
            patch["aliases"] = json.dumps(list(dict.fromkeys(ak for ak in (policy.merchant_key(str(a)) for a in data["aliases"]) if ak)), ensure_ascii=False)
        return patch

    def patch_merchant(self, raw_key, *, body, **_):
        key = unquote(raw_key)
        if not self.store.get("merchants", key):
            return _empty(404)
        patch = self._build_merchant_patch(self._body(body))
        if patch:
            self.store.merge("merchants", key, patch)
        return _json({"ok": True, "merchant": self._merchant_view(self.store.get("merchants", key))})

    def delete_merchant_rule(self, raw_key, idx_str, **_):
        key = unquote(raw_key)
        row = self.store.get("merchants", key)
        if not row:
            return _empty(404)
        idx = int(idx_str)
        rules = policy.merchant_amount_rules(row)
        if idx < 0 or idx >= len(rules):
            return _empty(404)
        rules.pop(idx)
        self.store.merge("merchants", key, {"amount_rules": json.dumps(rules, ensure_ascii=False)})
        updated = self.store.get("merchants", key)
        return _json({"ok": True, "merchant": self._merchant_view(updated)})

    # People

    def people(self, **_):
        breakdown = policy.person_formula_breakdown(self.store.rows("transactions", "deleted eq false"))
        return _json(
            {
                "summary": breakdown["summary"],
                "formula": breakdown["people"],
                "people": [
                    {
                        "key": row["RowKey"],
                        "name": row["name"],
                        "balance_pt": breakdown["people"].get(row["RowKey"], {}).get("balance_pt", 0),
                    }
                    for row in self.store.rows("people")
                ],
            }
        )

    def settle_person(self, key, *, body, now, **_):
        """Forgive what they owe (it becomes my spending), or keep what I hold (it needs no repaying)."""
        balance = policy.person_balances(self.store.rows("transactions", "deleted eq false")).get(key, 0)
        if not balance:
            raise Invalid("settled")
        self.core.settle_person(key, balance, now)
        return _json({"ok": True})

    # Dashboards

    DASHBOARD_WINDOWS = (3, 6, 12, 24)
    DASHBOARD_LIMITS = (5, 8, 10, 20)
    DASHBOARD_PREF_KEYS = ("version", "filters", "chartModes", "widgets", "kpis", "activePreset")
    MAX_PREFS_CHARS = 16_000

    def _dashboard_prefs(self):
        row = self.store.get("state", "dashboard-prefs")
        if not row or not row.get("data"):
            return None
        try:
            loaded = json.loads(row["data"])
            return loaded if isinstance(loaded, dict) else None
        except ValueError:
            return None

    def save_dashboard_prefs(self, *, body, **_):
        data = self._body(body)
        if not isinstance(data, dict):
            raise Invalid("prefs")
        prefs = {key: data[key] for key in self.DASHBOARD_PREF_KEYS if key in data}
        encoded = json.dumps(prefs, ensure_ascii=False)
        if len(encoded) > self.MAX_PREFS_CHARS:
            raise Invalid("prefs")
        self.store.put("state", "dashboard-prefs", {"data": encoded})
        return _json({"ok": True, "prefs": prefs})

    def categories_analytics(self, *, query, now, **_):
        resp = self.dashboard(query=query, now=now)
        data = json.loads(resp.body)
        return _json(
            data["category_analytics"]
            | {
                "period": data["period"],
                "month": data["month"],
                "months": data["months"],
                "filter_options": data["filter_options"],
            }
        )

    def dashboard(self, *, query, now, **_):
        today = now.astimezone(dates.TZ).date()
        write_version = getattr(self.store, "_write_version", 0)
        if self._dashboard_cache_version != write_version:
            self._dashboard_cache.clear()
            self._dashboard_cache_version = write_version
        cache_key = (today.isoformat(), tuple(sorted((k, str(v)) for k, v in (query or {}).items())))
        cached_body = self._dashboard_cache.get(cache_key)
        if cached_body is not None:
            return Response(200, cached_body, content_type="application/json; charset=utf-8")

        self.core._config(create=False)
        range_kind = query.get("range") or "month"
        if range_kind not in planner.ANALYTICS_RANGES:
            raise Invalid("range")
        month_param = query.get("month") or dates.current_month(now)
        key = _month(month_param)
        try:
            window = int(query.get("window") or HISTORY_MONTHS)
        except ValueError as error:
            raise Invalid("window") from error
        if window not in self.DASHBOARD_WINDOWS:
            raise Invalid("window")
        raw_kinds = query.get("kinds") or "free"
        requested_kinds = [part.strip() for part in raw_kinds.split(",") if part.strip()]
        if not requested_kinds or any(kind not in ("free", "fixed", "goal") for kind in requested_kinds):
            raise Invalid("kinds")
        kinds = tuple(kind for kind in ("free", "fixed", "goal") if kind in requested_kinds)
        basis = query.get("basis") or "mine"
        if basis not in ("mine", "gross"):
            raise Invalid("basis")
        try:
            limit = int(query.get("limit") or planner.TOP_NOTES)
        except ValueError as error:
            raise Invalid("limit") from error
        if limit not in self.DASHBOARD_LIMITS:
            raise Invalid("limit")
        sort = query.get("sort") or "amount"
        if sort not in ("amount", "count"):
            raise Invalid("sort")

        accounts = self.core.read_accounts()
        categories_rows = self.store.rows("categories")
        valuations = self.store.rows("valuations")
        trades = [row for row in self.store.rows("trades") if not row.get("deleted")]
        plans = self.store.rows("plans")

        account = _text(query.get("account", ""), "account", 40)
        if account and account not in {row["RowKey"] for row in accounts}:
            raise Invalid("account")
        category = _text(query.get("category", ""), "category", policy.CATEGORY_MAX)
        cat_key = policy.category_key(category) if category else ""

        today = now.astimezone(dates.TZ).date()
        all_rows = self.store.rows("transactions", "deleted eq false") if range_kind == "all" else None
        try:
            bounds = planner.resolve_range(range_kind, key, query.get("from", ""), query.get("to", ""), all_rows or (), today)
        except ValueError as error:
            raise Invalid(str(error) if str(error) in ("range", "from", "to") else "date") from error

        anchor = bounds["anchor_month"]
        dropdown_anchor = max(anchor, dates.current_month(now))
        config = self.core._config(create=False)
        is_income = config.get("budget_mode") == "income"
        pool_start = config.get("pool_start", "") if is_income else ""
        budget = 0 if is_income else self.core.budget(anchor)
        trend_months = planner.recent_months(anchor, window)
        select_months = planner.recent_months(dropdown_anchor, max(HISTORY_MONTHS, window))
        if all_rows is not None:
            rows = all_rows
        else:
            date_candidates = [
                bounds["start"],
                bounds["prev_start"],
                date.fromisoformat(f"{trend_months[0]}-01"),
                date.fromisoformat(f"{anchor}-01"),
            ]
            if pool_start:
                date_candidates.append(date.fromisoformat(pool_start))
            earliest = min(d for d in date_candidates if d)
            rows = (
                self.store.transactions_since(dates.day_start_ms(earliest.isoformat()))
                if earliest > date(1970, 1, 1)
                else self.store.rows("transactions", "deleted eq false")
            )
        history = planner.month_history(
            rows, plans, trend_months, budget, account=account, cat_key=cat_key, basis=basis, include_budget=not is_income
        )
        this_month = history[-1]

        analytics_kinds = (*kinds, "refund") if "free" in kinds else kinds
        period_all = planner.filter_rows(rows, bounds["start"], bounds["end"], account=account)
        period_spend = planner.filter_rows(rows, bounds["start"], bounds["end"], kinds=analytics_kinds, account=account, cat_key=cat_key)
        prev_rows = (
            planner.filter_rows(rows, bounds["prev_start"], bounds["prev_end"], account=account)
            if bounds["prev_start"]
            else []
        )
        prev_spend = (
            planner.filter_rows(rows, bounds["prev_start"], bounds["prev_end"], kinds=analytics_kinds, account=account, cat_key=cat_key)
            if bounds["prev_start"]
            else []
        )
        pace_start = query.get("pace_start") or config.get("pace_start", "")
        if is_income:
            month_state = self.core.free(now, live_rows=rows)
            pool_start = month_state.start
            free_pool = [
                row
                for row in month_state.free_rows
                if (not account or row.get("account") == account)
                and (not cat_key or policy.in_category(row.get("category", ""), cat_key))
            ]
            dash_budget_pt = month_state.budget_pt
            dash_used_pt = sum(planner.free_delta(row) for row in free_pool) if (account or cat_key) else month_state.used_pt
            dash_remaining_pt = dash_budget_pt - dash_used_pt
            on_track = planner.spending_pace(free_pool, dash_budget_pt, anchor, today, pool_start=pool_start, pace_start=pace_start)
            series_budget_pt = dash_budget_pt if bounds["range"] == "month" else 0
        else:
            free_anchor = [
                row
                for row in rows
                if row["kind"] in ("free", "refund")
                and row["date"].startswith(anchor)
                and (not account or row.get("account") == account)
                and (not cat_key or policy.in_category(row.get("category", ""), cat_key))
            ]
            dash_budget_pt = this_month["budget_pt"]
            dash_used_pt = this_month["used_pt"]
            dash_remaining_pt = this_month["budget_pt"] - this_month["used_pt"]
            on_track = planner.spending_pace(free_anchor, budget, anchor, today, pace_start=pace_start)
            series_budget_pt = budget
        summary = planner.period_summary(
            [row for row in period_all if not cat_key or row["kind"] == "income" or policy.in_category(row.get("category", ""), cat_key)],
            [row for row in prev_rows if not cat_key or row["kind"] == "income" or policy.in_category(row.get("category", ""), cat_key)],
            bounds,
            analytics_kinds,
            basis=basis,
        )
        series = planner.period_series(period_spend, prev_spend, bounds, series_budget_pt, basis=basis)
        from falousi import cat_analytics, taxonomy

        nodes_v2 = taxonomy.compute_paths(categories_rows)
        merchants_rows = self.store.rows("merchants") if "merchants" in store_mod.PARTITIONS else ()
        rules_rows = self.store.rows("catrules") if "catrules" in store_mod.PARTITIONS else ()
        open_props = self.store.rows("proposals", "status eq 'open'")
        cat_analytics_payload = cat_analytics.build_category_analytics(
            period_rows=period_spend,
            prev_rows=prev_spend,
            all_rows=rows,
            nodes=nodes_v2,
            bounds=bounds,
            trend_months=trend_months,
            kinds=kinds,
            account=account,
            basis=basis,
            baseline=query.get("baseline") or "prev",
            merchants=merchants_rows,
            rules=rules_rows,
            open_proposals=open_props,
        )

        response = _json(
            {
                "mode": "income" if is_income else "monthly",
                "pool_start": pool_start,
                "month": anchor,
                "months": select_months[::-1],
                "budget_pt": dash_budget_pt,
                "used_pt": dash_used_pt,
                "remaining_pt": dash_remaining_pt,
                "fixed_pt": this_month["fixed_pt"],
                "goal_pt": this_month["goal_pt"],
                "income_pt": this_month["income_pt"],
                "on_track": on_track,
                "history": history,
                "top_notes": planner.top_notes(period_spend, basis=basis, limit=limit, sort=sort),
                "top_items": planner.top_items(period_spend, basis=basis, limit=limit, sort=sort),
                "top_merchants": planner.top_merchants(
                    period_spend,
                    merchants=self.store.rows("merchants") if "merchants" in store_mod.PARTITIONS else (),
                    basis=basis,
                    limit=limit,
                    sort=sort,
                ),
                "categories": planner.by_category(period_spend, categories_rows, basis=basis, limit=limit if limit != planner.TOP_NOTES else None, sort=sort),
                "category_analytics": cat_analytics_payload,
                "net_worth": planner.net_worth_history(accounts, rows, valuations, trend_months, trades),
                "money": planner.money_now(accounts, rows, valuations, trades),
                "period": {
                    "range": bounds["range"],
                    "from": bounds["start"].isoformat(),
                    "to": bounds["end"].isoformat(),
                    "days": summary["days"],
                    "anchor_month": anchor,
                },
                "summary": summary,
                "basis_formula": planner.basis_totals(period_spend),
                "cashflow_formula": planner.cashflow_formula(this_month),
                "series": series,
                "by_account": planner.spending_by_account(accounts, period_all, rows, kinds=analytics_kinds, cat_key=cat_key, basis=basis),
                "by_weekday": planner.spending_by_weekday(period_spend, bounds["start"], bounds["end"], basis=basis),
                "filter_options": {
                    "accounts": [{"id": row["RowKey"], "name": row["name"], "type": row["type"], "archived": bool(row.get("archived"))} for row in accounts],
                    "categories": sorted({row["canonical"] for row in categories_rows}),
                    "people": [{"key": key, "name": name} for key, name in self._names().items()],
                },
                "prefs": self._dashboard_prefs(),
            }
        )
        if getattr(self.store, "_write_version", 0) == write_version:
            if len(self._dashboard_cache) >= DASHBOARD_CACHE_MAX:
                self._dashboard_cache.clear()
            self._dashboard_cache[cache_key] = response.body
        return response

    # Investments

    def _investment_account_or_invalid(self, raw_account):
        try:
            return self.core.resolve_investment_account(_text(raw_account or "", "account", 40) or None)
        except ValueError as error:
            raise Invalid("account") from error

    def investments_view(self, **_):
        trades = [row for row in self.store.rows("trades") if not row.get("deleted")]
        valuations = self.store.rows("valuations")
        accounts = self.core.read_accounts()
        rows_live = self.store.rows("transactions", "deleted eq false")
        inv_values = planner.account_investment_values(accounts, rows_live, valuations, trades)
        active_inv = [acc for acc in accounts if acc.get("type") == "investment" and not acc.get("archived")]
        total_pt = (
            sum(inv_values[acc["RowKey"]]["value_pt"] for acc in active_inv if acc["RowKey"] in inv_values)
            if active_inv
            else planner.invested_value(valuations)
        )
        at_cost = any(inv_values.get(acc["RowKey"], {}).get("at_cost") for acc in active_inv)
        holdings = investments.holdings_view(trades, planner.latest_by_ticker(valuations))
        total_cost_pt = sum(h["cost_pt"] or 0 for h in holdings)
        total_holdings_value_pt = sum(
            (h["value_pt"] if h["value_pt"] is not None else (h["cost_pt"] or 0)) for h in holdings
        )
        total_unrealized_pt = sum(h["unrealized_pt"] or 0 for h in holdings)
        total_realized_pt = sum(h["realized_pt"] or 0 for h in holdings)
        return _json(
            {
                "total_pt": total_pt,
                "at_cost": at_cost,
                "formula": {
                    "total_cost_pt": total_cost_pt,
                    "total_value_pt": total_holdings_value_pt,
                    "total_unrealized_pt": total_unrealized_pt,
                    "total_realized_pt": total_realized_pt,
                    "holdings_count": len(holdings),
                    "trades_count": len(trades),
                },
                "accounts": [
                    {
                        "id": acc["RowKey"],
                        "name": acc["name"],
                        "type": acc["type"],
                        "archived": bool(acc.get("archived")),
                        "value_pt": inv_values.get(acc["RowKey"], {}).get("value_pt", 0),
                        "at_cost": bool(inv_values.get(acc["RowKey"], {}).get("at_cost")),
                    }
                    for acc in active_inv
                ],
                "holdings": holdings,
                "trades": [
                    {
                        "id": row["RowKey"],
                        "account": row.get("account", ""),
                        "ticker": row["ticker"],
                        "side": row["side"],
                        "quantity": row["quantity"],
                        "price_pt": row["price_pt"],
                        "fees_pt": row.get("fees_pt", 0),
                        "trade_date": row.get("trade_date", ""),
                        "source": row.get("source", ""),
                    }
                    for row in trades
                ],
                "account_values": [
                    {"account": account, "value_pt": value}
                    for (account, ticker), value in planner.latest_values(valuations).items()
                    if not ticker
                ],
            }
        )

    def add_trade(self, *, body, now, **_):
        self.core._config()
        data = self._body(body)
        if data.get("side") not in ("buy", "sell"):
            raise Invalid("side")
        quantity = float(data.get("quantity") or 0)
        if quantity <= 0:
            raise Invalid("quantity")
        account = self._investment_account_or_invalid(data.get("account"))
        self.core.save_trade(
            {
                "ticker": _text(data.get("ticker"), "ticker", 40, True),
                "side": data["side"],
                "quantity": quantity,
                "price_pt": _pt(data.get("price"), "price"),
                "fees_pt": _pt(data.get("fees", 0), "fees", 0),
            },
            _date(data.get("date") or dates.local_date(now)),
            "form",
            "",
            now,
            account=account,
        )
        return _json({"ok": True})

    def delete_trade(self, row_key, **_):
        if not self.store.get("trades", row_key):
            return _empty(404)
        self.store.merge("trades", row_key, {"deleted": True})
        return _json({"ok": True})

    def add_valuation(self, *, body, now, **_):
        data = self._body(body)
        account = self._investment_account_or_invalid(data.get("account"))
        self.core.save_valuation(
            account,
            _text(data.get("ticker", ""), "ticker", 40),
            _pt(data.get("value"), "value", 0),
            _date(data.get("as_of") or dates.local_date(now)),
            "form",
            now,
        )
        return _json({"ok": True})

    # Static files

    # Traces: read and deleted by the owner only, behind the session like every route above

    def _trace_id(self, value):
        if not self.traces or not trace.TRACE_ID.fullmatch(value or ""):
            raise Invalid("trace")
        return value

    def traces_page(self, *, query, **_):
        after = query.get("after", "")
        if after:
            self._trace_id(after)
        if not self.traces:
            return _json({"traces": [], "next": ""})
        rows, after = self.traces.page(after, TRACE_PAGE, *trace_filters(query))
        return _json({"traces": [trace_view(row, TRACE_SNIPPET) for row in rows], "next": after})

    def trace_stats(self, *, query, now, **_):
        days = query.get("days", "30")
        if days not in ("7", "30", "90"):
            raise Invalid("days")
        days = int(days)
        today = now.astimezone(dates.TZ).date()
        rows = self.traces.since((today - timedelta(days=days)).isoformat()) if self.traces else []
        figures = trace.stats(rows, today, days)
        return _json(figures | {"month_usd": round(usage.month_usd(self.store, now), 4), "cap_usd": usage.cap_usd()})

    def trace_detail(self, trace_id, **_):
        trace_id = self._trace_id(trace_id)
        row = self.traces.row(trace_id)
        root = None if row.get("status") == "outsider" else self.traces.tree(trace_id)["root"]
        extra = {"writes": json.loads(row.get("writes") or "[]"), "corrections": json.loads(row.get("corrections") or "[]")}
        return _json({"trace": trace_view(row) | extra, "root": root})

    def flag_trace(self, trace_id, *, body, **_):
        note = _text(self._body(body).get("note", ""), "note", 1000)
        self.traces.mark(self._trace_id(trace_id), "bad", note=note)
        return _json({"ok": True})

    def save_eval_case(self, trace_id, *, body, **_):
        """The owner's expected answer for one input, in the same shape as tests/fixtures/phrases.jsonl."""
        data = self._body(body)
        intent = data.get("intent")
        if intent not in EVAL_INTENTS:
            raise Invalid("intent")
        amounts = data.get("amounts") or []
        if not isinstance(amounts, list) or not all(isinstance(value, int | float) and value > 0 for value in amounts):
            raise Invalid("amounts")
        offset = int(data.get("date_offset_days") or 0)
        if not -7 <= offset <= 0:
            raise Invalid("date_offset_days")
        case = {"text": _text(data.get("text"), "text", 500, True), "intent": intent, "amounts": amounts, "date_offset_days": offset}
        if data.get("kind"):
            if data["kind"] not in FORM_KINDS:
                raise Invalid("kind")
            case["kind"] = data["kind"]
        case_id = self.traces.save_case(self._trace_id(trace_id), case)
        return _json({"id": case_id})

    def eval_cases(self, **_):
        return _json({"cases": self.traces.list_cases() if self.traces else []})

    def eval_case_audio(self, case_id, **_):
        data, content_type = self.traces.case_audio(self._trace_id(case_id))
        if not content_type.startswith("audio/"):
            content_type = "application/octet-stream"
        return Response(200, data, headers={"Content-Disposition": "attachment"}, content_type=content_type)

    def delete_eval_case(self, case_id, **_):
        self.traces.delete_case(self._trace_id(case_id))
        return _json({"deleted": case_id})

    def clear_trace_flag(self, trace_id, **_):
        self.traces.clear(self._trace_id(trace_id))
        return _json({"ok": True})

    def trace_media(self, trace_id, number, **_):
        data, content_type = self.traces.media(self._trace_id(trace_id), number)
        # Only audio and images play in the page; anything else downloads, so stored bytes can never run as a page.
        if content_type.startswith(("audio/", "image/")):
            return Response(200, data, headers={"Cache-Control": "private, max-age=86400"}, content_type=content_type)
        return Response(200, data, headers={"Content-Disposition": "attachment"}, content_type="application/octet-stream")

    def delete_trace(self, trace_id, **_):
        self.traces.delete(self._trace_id(trace_id))
        return _json({"deleted": trace_id})

    @staticmethod
    def _accepts_gzip(headers):
        for key, value in (headers or {}).items():
            if key.lower() != "accept-encoding":
                continue
            for token in str(value).split(","):
                name, _, params = token.strip().partition(";")
                if name.strip().lower() == "gzip" and "q=0" not in params.replace(" ", "").lower():
                    return True
        return False

    def _static(self, path, headers=None):
        relative = path.lstrip("/") or "index.html"
        target = (DIST / relative).resolve()
        if not target.is_relative_to(DIST.resolve()) or not target.is_file():
            target = DIST / "index.html"  # the app routes on the client
            if not target.is_file():
                return _empty(404)
        content_type = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        if target.suffix == ".webmanifest":
            content_type = "application/manifest+json"
        cache = "public, max-age=31536000, immutable" if "/assets/" in target.as_posix() else "no-cache"
        stat = target.stat()
        stamp = (target, stat.st_mtime_ns, stat.st_size)
        cached = self._static_cache.get(stamp)
        if cached is None:
            raw_bytes = target.read_bytes()
            gz_bytes = gzip.compress(raw_bytes, compresslevel=6) if target.suffix.lower() in GZIP_EXTS else None
            cached = (raw_bytes, gz_bytes)
            if len(self._static_cache) >= 128:
                self._static_cache.clear()
            self._static_cache[stamp] = cached
        raw_bytes, gz_bytes = cached
        resp_headers = {"Cache-Control": cache}
        if gz_bytes is not None:
            resp_headers["Vary"] = "Accept-Encoding"
            if self._accepts_gzip(headers):
                resp_headers["Content-Encoding"] = "gzip"
                return Response(body=gz_bytes, content_type=content_type, headers=resp_headers)
        return Response(body=raw_bytes, content_type=content_type, headers=resp_headers)
