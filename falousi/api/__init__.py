"""Web port: JSON API, Clerk/multi-user routing, and static files."""

from __future__ import annotations

import json
import re
import time
from datetime import datetime
from typing import Any

from azure.core.exceptions import ResourceNotFoundError

from falousi import trace
from falousi.api.admin_routes import AdminRoutesMixin
from falousi.api.agent_routes import AgentRoutesMixin
from falousi.api.auth_routes import AuthRoutesMixin
from falousi.api.capture_routes import CaptureRoutesMixin
from falousi.api.categories_routes import CategoriesRoutesMixin
from falousi.api.catrules_routes import CatRulesRoutesMixin
from falousi.api.dashboard_routes import DashboardRoutesMixin
from falousi.api.entries_routes import EntriesRoutesMixin
from falousi.api.entry_bulk_routes import EntryBulkRoutesMixin
from falousi.api.entry_edit_routes import EntryEditRoutesMixin
from falousi.api.entry_receipt_routes import EntryReceiptRoutesMixin
from falousi.api.friends_routes import FriendsRoutesMixin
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
from falousi.api.memory_routes import MemoryRoutesMixin
from falousi.api.merchants_routes import MerchantsRoutesMixin
from falousi.api.planner_routes import PlannerRoutesMixin
from falousi.api.request_scope import (
    SUPER_ADMIN_ROUTE,
    RequestScopeMixin,
    active_scope,
    last_uid,
)
from falousi.api.route_table import build_route_table
from falousi.api.settings_routes import SettingsRoutesMixin
from falousi.api.static_webhook_routes import StaticWebhookRoutesMixin
from falousi.storage import store as store_mod

DIST = _DEFAULT_DIST


class WebApi(
    RequestScopeMixin,
    AuthRoutesMixin,
    AdminRoutesMixin,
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
    MemoryRoutesMixin,
    MerchantsRoutesMixin,
    PlannerRoutesMixin,
    DashboardRoutesMixin,
    InvestmentsRoutesMixin,
    FriendsRoutesMixin,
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
        translate: Any = None,
        traces: Any = None,
        read_sms: Any = None,
        read_mapping: Any = None,
        suggest_budget: Any = None,
        inbound_sms_secret: str = "",
        *,
        clerk_jwt_key: str = "",
        clerk_publishable_key: str = "",
        super_admin_email: str = "",
        allowed_chat_id: int | None = None,
        bot_username: str = "",
        users: Any = None,
        friends: Any = None,
        notify_user: Any = None,
        clerk_client: Any = None,
        user_runtime: Any = None,
        core_factory: Any = None,
    ) -> None:
        self._init_scope(
            core,
            agent,
            read_screenshot,
            read_sms,
            suggest_budget,
            notify,
            clerk_jwt_key=clerk_jwt_key,
            clerk_publishable_key=clerk_publishable_key,
            super_admin_email=super_admin_email,
            allowed_chat_id=allowed_chat_id,
            bot_username=bot_username,
            users=users,
            friends=friends,
            notify_user=notify_user,
            clerk_client=clerk_client,
            user_runtime=user_runtime,
            core_factory=core_factory,
        )
        self.read_mapping = read_mapping
        self.inbound_sms_secret = inbound_sms_secret
        self.secret = secret
        self.base_url = base_url.rstrip("/")
        self.listen = listen
        self.inbound_secret = inbound_secret
        self.read_email = read_email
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
        last_uid.set("owner")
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
        if route == "auth/config" and method == "GET":
            return self.auth_config()
        if route == "auth/status" and method == "GET":
            return self.auth_status(headers=headers, now=now)

        user, reason = self._authenticate(headers, now)
        if user is None:
            return _empty(403 if reason in ("not_invited", "suspended") else 401)
        if user.get("role") != "super_admin":
            trace.redact()
            if SUPER_ADMIN_ROUTE.fullmatch(route):
                return _empty(403)
        if method != "GET" and not self._origin_ok(headers):
            return _empty(403)

        scope = self._build_scope(user)
        last_uid.set(user["id"])
        token = active_scope.set(scope)
        try:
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
        finally:
            active_scope.reset(token)

    def _routes(self) -> list[tuple[str, dict[str, Any]]]:
        return build_route_table(self)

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
