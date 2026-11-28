"""Web port: JSON API, login pages and static files. Every rule stays in Core and planner."""

from __future__ import annotations

import json
import re
import time
from datetime import datetime
from typing import Any

from azure.core.exceptions import ResourceNotFoundError

from falousi.api import auth
from falousi.api.agent_routes import AgentRoutesMixin
from falousi.api.capture_routes import CaptureRoutesMixin
from falousi.api.categories_routes import CategoriesRoutesMixin
from falousi.api.catrules_routes import CatRulesRoutesMixin
from falousi.api.dashboard_routes import DashboardRoutesMixin
from falousi.api.entries_routes import EntriesRoutesMixin
from falousi.api.entry_bulk_routes import EntryBulkRoutesMixin
from falousi.api.entry_edit_routes import EntryEditRoutesMixin
from falousi.api.entry_receipt_routes import EntryReceiptRoutesMixin
from falousi.api.helpers import (
    _DEFAULT_DIST,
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
    LOGIN_FORM,
    LOGIN_LOCKED,
    LOGIN_PAGE,
    LOGIN_WRONG,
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
from falousi.api.home_routes import HomeRoutesMixin
from falousi.api.import_routes import ImportRoutesMixin
from falousi.api.investments_routes import InvestmentsRoutesMixin
from falousi.api.planner_routes import PlannerRoutesMixin
from falousi.api.settings_routes import SettingsRoutesMixin
from falousi.api.static_webhook_routes import StaticWebhookRoutesMixin
from falousi.storage import store as store_mod

DIST = _DEFAULT_DIST


class WebApi(
    HomeRoutesMixin,
    CaptureRoutesMixin,
    StaticWebhookRoutesMixin,
    EntriesRoutesMixin,
    EntryEditRoutesMixin,
    EntryReceiptRoutesMixin,
    EntryBulkRoutesMixin,
    ImportRoutesMixin,
    CategoriesRoutesMixin,
    CatRulesRoutesMixin,
    PlannerRoutesMixin,
    DashboardRoutesMixin,
    InvestmentsRoutesMixin,
    AgentRoutesMixin,
    SettingsRoutesMixin,
):
    """HTTP router and request handler for the Falousi web app and inbound webhooks."""

    def __init__(
        self,
        core: Any,
        secret: str,
        base_url: str,
        listen: Any,
        agent: Any = None,
        inbound_secret: str = "",
        read_email: Any = None,
        read_screenshot: Any = None,
        notify: Any = None,
        password_hash: str = "",
        translate: Any = None,
        traces: Any = None,
        read_sms: Any = None,
        read_mapping: Any = None,
        suggest_budget: Any = None,
        inbound_sms_secret: str = "",
    ) -> None:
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
        self._dashboard_cache = {}
        self._dashboard_cache_version = -1

    def handle(
        self,
        method: str,
        path: str,
        query: dict[str, Any],
        headers: dict[str, Any],
        body: bytes,
        now: datetime,
    ) -> Response:
        """Dispatch a normalized HTTP request with security and Server-Timing headers."""
        norm_path = "/" + path.strip("/")
        started = time.perf_counter_ns()
        with store_mod.timing_reads() as counts:
            if norm_path == "/login":
                response = self._login(method, query, headers, body, now)
            elif norm_path.startswith("/api/"):
                response = self._api(method, norm_path[5:], query, headers, body, now)
            else:
                response = self._static(norm_path, headers)
        total_ms = (time.perf_counter_ns() - started) / 1_000_000
        store_ms = counts[1] / 1_000_000
        secured = self._secured(response)
        secured.headers = dict(secured.headers) | {
            "Server-Timing": (
                f'total;dur={total_ms:.2f}, store;desc="{counts[0]}";dur={store_ms:.2f}'
            )
        }
        return secured

    def _api(
        self,
        method: str,
        route: str,
        query: dict[str, Any],
        headers: dict[str, Any],
        body: bytes,
        now: datetime,
    ) -> Response:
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
                    return handlers[method](
                        *match.groups(), query=query, headers=headers, body=body, now=now
                    )
                except Invalid as error:
                    return _json({"error": str(error)}, 400)
                except ResourceNotFoundError:
                    return _empty(404)
        return _empty(404)

    def _routes(self) -> list[tuple[str, dict[str, Any]]]:
        routes: list[tuple[str, dict[str, Any]]] = [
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
            (
                r"entries/([\w-]+)/reimburse",
                {"GET": self.reimburse_candidates_view, "POST": self.reimburse_entry},
            ),
            (r"entries/([\w-]+)/restore", {"POST": self.restore_entry}),
            (
                r"entries/([\w-]+)",
                {"GET": self.get_entry, "PATCH": self.edit_entry, "DELETE": self.delete_entry},
            ),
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
            (
                r"traces/([\w-]+)/flag",
                {"POST": self.flag_trace, "DELETE": self.clear_trace_flag},
            ),
            (r"traces/([\w-]+)/eval", {"POST": self.save_eval_case}),
            (r"evalcases", {"GET": self.eval_cases}),
            (r"evalcases/([\w-]+)", {"DELETE": self.delete_eval_case}),
            (r"evalcases/([\w-]+)/audio", {"GET": self.eval_case_audio}),
        ]
        if self.agent:
            return routes + self.agent.web_routes()
        return [
            *routes,
            (r"inbox", {"GET": self._fallback_inbox}),
            (r"proposals/([\w-]+)/approve", {"POST": self._fallback_approve}),
            (r"proposals/([\w-]+)/reject", {"POST": self._fallback_reject}),
        ]

    def _names(self) -> dict[str, str]:
        return {row["RowKey"]: row["name"] for row in self.store.rows("people")}

    def _body(self, body: bytes) -> dict[str, Any]:
        try:
            return json.loads(body or b"{}")
        except ValueError as error:
            raise Invalid("body") from error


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
    "LOGIN_FORM",
    "LOGIN_LOCKED",
    "LOGIN_PAGE",
    "LOGIN_WRONG",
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
