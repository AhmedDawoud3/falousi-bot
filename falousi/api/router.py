"""HTTP router and request dispatcher (`WebApi`) for the Falousi web app and webhooks."""

from __future__ import annotations

import gzip
import hashlib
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
from falousi.api.helpers import Invalid, Response, _empty, _json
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
from falousi.api.static_files import _etag_matches, accepts_gzip, is_static_path
from falousi.api.static_webhook_routes import StaticWebhookRoutesMixin
from falousi.domain import dates
from falousi.storage import store as store_mod

_GZIP_MIN_BYTES = 512
_RESPONSE_CACHE_MAX = 128
_RESPONSE_CACHE_TTL_S = 30.0
_RESPONSE_CACHE_TABLES: dict[str, tuple[str, ...]] = {
    "home": (
        "transactions",
        "accounts",
        "categories",
        "merchants",
        "valuations",
        "trades",
        "plans",
        "allocations",
        "goals",
        "people",
        "proposals",
        "state",
    ),
    "entries": (
        "transactions",
        "accounts",
        "categories",
        "merchants",
        "people",
        "state",
    ),
}
_CACHE_BUST_PREFIXES = ("friends", "admin/", "auth/", "settings")


def _finalize_json_response(response: Response, headers: dict[str, Any]) -> Response:
    """Attach weak ETag, private Cache-Control/Vary, 304 check, and optional gzip."""
    etag = f'W/"{hashlib.sha256(response.body).hexdigest()[:16]}"'
    meta = {
        "ETag": etag,
        "Cache-Control": "private, no-cache",
        "Vary": "Accept-Encoding, Authorization, Cookie",
    }
    if _etag_matches(headers, etag):
        return Response(304, b"", headers=response.headers | meta)
    out_headers = dict(response.headers) | meta
    out_body = response.body
    if len(out_body) >= _GZIP_MIN_BYTES and accepts_gzip(headers):
        out_body = gzip.compress(out_body, compresslevel=5)
        out_headers["Content-Encoding"] = "gzip"
    return Response(
        response.status, out_body, headers=out_headers, content_type=response.content_type
    )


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
        self._response_cache: dict[tuple[Any, ...], tuple[float, bytes]] = {}
        compiled = [
            (re.compile(pattern), handlers) for pattern, handlers in build_route_table(self)
        ]
        self._compiled_routes = compiled
        self._route_cache: tuple[Any, list[tuple[re.Pattern[str], dict[str, Any]]]] = (
            self._default_agent,
            compiled,
        )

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
        clean_path = path.strip("/")
        norm_path = "/" + clean_path
        last_uid.set("owner")
        started = time.perf_counter_ns()
        with store_mod.timing_reads() as counts:
            if not is_static_path(clean_path):
                if clean_path == "login":
                    response = self._login(method, query, headers, body, now)
                else:
                    response = self._api(method, clean_path[4:], query, headers, body, now)
            else:
                response = self._static(norm_path, headers)
        if (
            method == "GET"
            and not is_static_path(clean_path)
            and clean_path != "login"
            and response.status == 200
            and response.body
            and response.content_type.startswith("application/json")
        ):
            response = _finalize_json_response(response, headers)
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
            return self._dispatch_route(user["id"], method, route, query, headers, body, now)
        finally:
            active_scope.reset(token)

    def _get_compiled_routes(self) -> list[tuple[re.Pattern[str], dict[str, Any]]]:
        if "_routes" in self.__dict__ or type(self)._routes is not WebApi._routes:
            return [(re.compile(pattern), handlers) for pattern, handlers in self._routes()]
        cached_agent, compiled = self._route_cache
        agent = self.agent
        if agent is not cached_agent:
            compiled = [
                (re.compile(pattern), handlers) for pattern, handlers in build_route_table(self)
            ]
            self._compiled_routes = compiled
            self._route_cache = (agent, compiled)
        return compiled

    def _response_cache_key(
        self, user_id: str, route: str, query: dict[str, Any], now: datetime
    ) -> tuple[Any, ...] | None:
        tables = _RESPONSE_CACHE_TABLES.get(route)
        if tables is None:
            return None
        store = self.store
        version = (
            store.table_version(*tables)
            if hasattr(store, "table_version")
            else getattr(store, "_write_version", 0)
        )
        query_tuple = tuple(sorted((str(k), str(v)) for k, v in (query or {}).items()))
        return (user_id, route, query_tuple, now.astimezone(dates.TZ).date().isoformat(), version)

    def _cached_response(self, key: tuple[Any, ...] | None) -> Response | None:
        if key is None:
            return None
        entry = self._response_cache.get(key)
        if entry is None:
            return None
        expires_at, payload = entry
        if time.monotonic() >= expires_at:
            self._response_cache.pop(key, None)
            return None
        return Response(200, payload, content_type="application/json; charset=utf-8")

    def _store_response(self, key: tuple[Any, ...] | None, response: Response) -> None:
        if (
            key is None
            or response.status != 200
            or not response.body
            or not response.content_type.startswith("application/json")
        ):
            return
        if len(self._response_cache) >= _RESPONSE_CACHE_MAX:
            self._response_cache.clear()
        self._response_cache[key] = (time.monotonic() + _RESPONSE_CACHE_TTL_S, response.body)

    def _dispatch_route(
        self,
        user_id: str,
        method: str,
        route: str,
        query: dict[str, Any],
        headers: dict[str, Any],
        body: bytes,
        now: datetime,
    ) -> Response:
        cache_key = (
            self._response_cache_key(user_id, route, query, now) if method == "GET" else None
        )
        cached = self._cached_response(cache_key)
        if cached is not None:
            return cached
        for pattern, handlers in self._get_compiled_routes():
            match = pattern.fullmatch(route)
            if not match or method not in handlers:
                continue
            try:
                response = handlers[method](
                    *match.groups(), query=query, headers=headers, body=body, now=now
                )
            except Invalid as error:
                return _json({"error": str(error)}, 400)
            except ResourceNotFoundError:
                return _empty(404)
            if method != "GET" and route.startswith(_CACHE_BUST_PREFIXES):
                self._response_cache.clear()
            elif (
                cache_key is not None
                and self._response_cache_key(user_id, route, query, now) == cache_key
            ):
                self._store_response(cache_key, response)
            return response
        return _empty(404)

    def _routes(self) -> list[tuple[str, dict[str, Any]]]:
        return build_route_table(self)

    def _names(self) -> dict[str, str]:
        return {row["RowKey"]: row["name"] for row in self.store.rows("people")}

    def _body(self, body: bytes) -> dict[str, Any]:
        try:
            return json.loads(body or b"{}")
        except ValueError as error:
            raise Invalid("body") from error
