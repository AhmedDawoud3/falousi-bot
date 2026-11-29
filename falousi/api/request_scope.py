"""Request-scoped user authentication, runtime resolution, and ContextVar accessors."""

from __future__ import annotations

import re
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from falousi.api import auth
from falousi.api.helpers import _ApiHost

_OWNER_FALLBACK = {
    "id": "owner",
    "email": "",
    "clerk_id": "",
    "handle": "",
    "display_name": "Owner",
    "role": "super_admin",
    "status": "active",
    "telegram_chat_id": "",
    "ai_cap_usd": 0.0,
}
SUPER_ADMIN_ROUTE = re.compile(
    r"^(?:admin(?:/.*)?|traces(?:/.*)?|evalcases(?:/.*)?|backup(?:/send)?|restore)$"
)


@dataclass
class RequestScope:
    """Isolated dependencies active for a single HTTP API call."""

    user: dict[str, Any]
    store: Any
    core: Any
    agent: Any
    read_screenshot: Any
    read_sms: Any
    suggest_budget: Any
    notify: Any


active_scope: ContextVar[RequestScope | None] = ContextVar("webapi_scope", default=None)
last_uid: ContextVar[str] = ContextVar("webapi_last_uid", default="owner")


class RequestScopeMixin(_ApiHost):
    """Provide ContextVar-backed per-user properties and Clerk/cookie authentication."""

    _default_core: Any
    _default_agent: Any
    _default_read_screenshot: Any
    _default_read_sms: Any
    _default_suggest_budget: Any
    _default_notify: Any
    _user_runtime: Any
    _core_factory: Any
    _factory_cores: dict[str, Any]

    def _init_scope(
        self,
        core: Any,
        agent: Any,
        read_screenshot: Any,
        read_sms: Any,
        suggest_budget: Any,
        notify: Any,
        *,
        clerk_jwt_key: str,
        clerk_publishable_key: str,
        super_admin_email: str,
        allowed_chat_id: int | None,
        bot_username: str,
        users: Any,
        friends: Any,
        notify_user: Any,
        clerk_client: Any,
        user_runtime: Any,
        core_factory: Any,
    ) -> None:
        self._default_core = core
        self.root_store = core.store
        self._default_agent = agent
        self._default_read_screenshot = read_screenshot
        self._default_read_sms = read_sms
        self._default_suggest_budget = suggest_budget
        self._default_notify = notify
        self.clerk_jwt_key = clerk_jwt_key
        self.clerk_publishable_key = clerk_publishable_key
        self.super_admin_email = super_admin_email
        self.allowed_chat_id = allowed_chat_id
        self.bot_username = bot_username
        self.users = users
        self.friends = friends
        self.notify_user = notify_user
        self.clerk_client = clerk_client
        self._user_runtime = user_runtime
        self._core_factory = core_factory
        self._factory_cores = {}

    @property
    def last_authenticated_user_id(self) -> str:
        return last_uid.get()

    @property
    def current_user(self) -> dict[str, Any]:
        scope = active_scope.get()
        if scope is not None:
            return scope.user
        return (self.users.get("owner") if self.users else None) or dict(_OWNER_FALLBACK)

    @property
    def core(self) -> Any:
        scope = active_scope.get()
        return scope.core if scope is not None else self._default_core

    @core.setter
    def core(self, value: Any) -> None:
        self._default_core = value

    @property
    def store(self) -> Any:
        scope = active_scope.get()
        return scope.store if scope is not None else self.root_store

    @property
    def agent(self) -> Any:
        scope = active_scope.get()
        return scope.agent if scope is not None else self._default_agent

    @agent.setter
    def agent(self, value: Any) -> None:
        self._default_agent = value

    @property
    def read_screenshot(self) -> Any:
        scope = active_scope.get()
        return scope.read_screenshot if scope is not None else self._default_read_screenshot

    @read_screenshot.setter
    def read_screenshot(self, value: Any) -> None:
        self._default_read_screenshot = value

    @property
    def read_sms(self) -> Any:
        scope = active_scope.get()
        return scope.read_sms if scope is not None else self._default_read_sms

    @read_sms.setter
    def read_sms(self, value: Any) -> None:
        self._default_read_sms = value

    @property
    def suggest_budget(self) -> Any:
        scope = active_scope.get()
        return scope.suggest_budget if scope is not None else self._default_suggest_budget

    @suggest_budget.setter
    def suggest_budget(self, value: Any) -> None:
        self._default_suggest_budget = value

    @property
    def notify(self) -> Any:
        scope = active_scope.get()
        return scope.notify if scope is not None else self._default_notify

    @notify.setter
    def notify(self, value: Any) -> None:
        self._default_notify = value

    def _maybe_auto_friend(self, user: dict[str, Any] | None, now: datetime) -> None:
        inviter = (user or {}).get("auto_friend_by") or ""
        if user and inviter and self.friends and self.users:
            self.friends.connect_friends(inviter, user["id"], self.users, now)

    def _resolve_clerk_user(self, claims: dict[str, str], now: datetime) -> dict[str, Any] | None:
        user = self.users.by_clerk_id(claims["clerk_id"])
        if user is not None:
            return user
        email = claims["email"] or (
            self.clerk_client.get_user_email(claims["clerk_id"]) if self.clerk_client else ""
        )
        resolved = self.users.resolve_clerk_login(
            claims["clerk_id"],
            email,
            now,
            super_admin_email=self.super_admin_email,
            allowed_chat_id=self.allowed_chat_id,
        )
        self._maybe_auto_friend(resolved, now)
        return resolved

    def _authenticate(
        self, headers: dict[str, Any], now: datetime
    ) -> tuple[dict[str, Any] | None, str]:
        token = auth.extract_clerk_token(headers)
        if token and self.clerk_jwt_key:
            claims = auth.verify_clerk_jwt(
                token, self.clerk_jwt_key, now, expected_azp=self.base_url
            )
            if claims is None:
                return None, "invalid_token"
            if not self.users:
                return dict(_OWNER_FALLBACK), ""
            user = self._resolve_clerk_user(claims, now)
            if user is None:
                return None, "not_invited"
            return (user, "") if user.get("status") == "active" else (None, "suspended")
        if auth.session_is_valid(self.secret, headers.get("cookie"), now):
            owner = (self.users.get("owner") if self.users else None) or dict(_OWNER_FALLBACK)
            return owner, ""
        return None, "unauthenticated"

    def _build_scope(self, user: dict[str, Any]) -> RequestScope:
        uid = user["id"]
        if uid == "owner":
            return RequestScope(
                user=user,
                store=self.root_store,
                core=self._default_core,
                agent=self._default_agent,
                read_screenshot=self._default_read_screenshot,
                read_sms=self._default_read_sms,
                suggest_budget=self._default_suggest_budget,
                notify=self._default_notify,
            )
        if self._user_runtime is not None:
            rt = self._user_runtime(uid)
            rt.store.ai_cap_usd = float(user.get("ai_cap_usd") or 0.0)
            return RequestScope(
                user=user,
                store=rt.store,
                core=rt.core,
                agent=rt.agent,
                read_screenshot=rt.read_photo,
                read_sms=rt.read_sms,
                suggest_budget=rt.suggest_budget,
                notify=rt.notify,
            )
        ustore = self.root_store.for_user(uid)
        ustore.ai_cap_usd = float(user.get("ai_cap_usd") or 0.0)
        ucore = self._factory_cores.get(uid)
        if ucore is None:
            ucore = self._core_factory(ustore) if self._core_factory else self._default_core
            self._factory_cores[uid] = ucore
        return RequestScope(
            user=user,
            store=ustore,
            core=ucore,
            agent=None,
            read_screenshot=self._default_read_screenshot,
            read_sms=self._default_read_sms,
            suggest_budget=self._default_suggest_budget,
            notify=None,
        )
