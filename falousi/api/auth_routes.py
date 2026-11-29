"""Public auth config/status, user profile (`/api/me`), `@handle` onboarding, and Telegram link."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from falousi.api.helpers import Invalid, Response, _ApiHost, _json
from falousi.llm import usage


def user_view(user: dict[str, Any], user_store: Any, now: datetime) -> dict[str, Any]:
    """Serialize an authenticated user profile with onboarding and AI spend state."""
    is_admin = user.get("role") == "super_admin"
    return {
        "id": user["id"],
        "email": user.get("email", ""),
        "handle": user.get("handle", ""),
        "display_name": user.get("display_name", ""),
        "role": user.get("role", "user"),
        "status": user.get("status", "active"),
        "needs_onboarding": not is_admin and not bool(user.get("handle")),
        "telegram_linked": bool(user.get("telegram_chat_id")),
        "sms_key_configured": bool(user.get("sms_token_hash")),
        "sms_key_hint": str(user.get("sms_token_hint") or ""),
        "ai_cap_usd": None if is_admin else float(user.get("ai_cap_usd") or 0.0),
        "ai_used_usd": round(usage.month_usd(user_store, now), 4),
    }


class AuthRoutesMixin(_ApiHost):
    """Serve Clerk frontend config, session status, `@handle` onboarding, and Telegram link."""

    def _auth_admin_routes(self) -> list[tuple[str, dict[str, Any]]]:
        return [
            (r"me", {"GET": self.me_view, "PATCH": self.onboard_me}),
            (r"me/onboard", {"POST": self.onboard_me}),
            (
                r"me/telegram-link",
                {"POST": self.create_my_telegram_link, "DELETE": self.delete_my_telegram_link},
            ),
            (
                r"me/sms-token",
                {"POST": self.create_my_sms_token, "DELETE": self.delete_my_sms_token},
            ),
            (r"admin/users", {"GET": self.admin_users}),
            (r"admin/users/([\w-]+)", {"PATCH": self.admin_patch_user}),
            (r"admin/invites", {"POST": self.admin_create_invite}),
            (r"admin/invites/([\w-]+)", {"DELETE": self.admin_revoke_invite}),
        ]

    def auth_config(self, **_: Any) -> Response:
        return _json(
            {
                "clerk_publishable_key": self.clerk_publishable_key,
                "bot_username": self.bot_username,
            }
        )

    def auth_status(self, *, headers: dict[str, Any], now: datetime, **_: Any) -> Response:
        base = {
            "clerk_publishable_key": self.clerk_publishable_key,
            "bot_username": self.bot_username,
        }
        user, reason = self._authenticate(headers, now)
        if user is None:
            out: dict[str, Any] = {"authenticated": False} | base
            if reason in ("not_invited", "suspended"):
                out["reason"] = reason
            return _json(out)
        ustore = self.root_store.for_user(user["id"])
        return _json({"authenticated": True, "user": user_view(user, ustore, now)} | base)

    def me_view(self, *, now: datetime, **_: Any) -> Response:
        return _json(user_view(self.current_user, self.store, now))

    def onboard_me(self, *, body: bytes, now: datetime, **_: Any) -> Response:
        if not self.users:
            raise Invalid("users_unavailable")
        data = self._body(body)
        raw_handle = str(data.get("handle") or "").strip()
        raw_name = str(data.get("display_name") or "").strip()[:60]
        try:
            updated = self.users.claim_handle(self.current_user["id"], raw_handle, raw_name, now)
        except ValueError as err:
            code = str(err)
            if code == "handle_taken":
                return _json({"error": "handle_taken"}, 409)
            raise Invalid(code) from err
        self._maybe_auto_friend(updated, now)
        return _json(user_view(updated, self.store, now))

    def create_my_telegram_link(self, *, now: datetime, **_: Any) -> Response:
        if not self.users:
            raise Invalid("users_unavailable")
        if self.current_user.get("role") == "super_admin":
            return _json(
                {
                    "token": "",
                    "url": f"https://t.me/{self.bot_username}" if self.bot_username else "",
                    "already_linked": bool(self.current_user.get("telegram_chat_id")),
                    "expires_minutes": 0,
                }
            )
        token = self.users.create_telegram_link_token(self.current_user["id"], now)
        url = (
            f"https://t.me/{self.bot_username}?start=link_{token}"
            if self.bot_username
            else f"tg://resolve?start=link_{token}"
        )
        return _json({"token": token, "url": url, "expires_minutes": 10})

    def delete_my_telegram_link(self, *, now: datetime, **_: Any) -> Response:
        if not self.users:
            raise Invalid("users_unavailable")
        try:
            updated = self.users.unlink_telegram(self.current_user["id"], now)
        except ValueError as err:
            raise Invalid(str(err)) from err
        return _json(user_view(updated, self.store, now))

    def create_my_sms_token(self, *, now: datetime, **_: Any) -> Response:
        if not self.users:
            raise Invalid("users_unavailable")
        try:
            raw, updated = self.users.rotate_sms_token(self.current_user["id"], now)
        except ValueError as err:
            raise Invalid(str(err)) from err
        base = self.base_url.rstrip("/")
        return _json(
            {
                "token": raw,
                "hint": updated["sms_token_hint"],
                "header": "X-SMS-Secret",
                "endpoint": f"{base}/api/inbound/sms" if base else "/api/inbound/sms",
                "user": user_view(updated, self.store, now),
            }
        )

    def delete_my_sms_token(self, *, now: datetime, **_: Any) -> Response:
        if not self.users:
            raise Invalid("users_unavailable")
        try:
            updated = self.users.revoke_sms_token(self.current_user["id"], now)
        except ValueError as err:
            raise Invalid(str(err)) from err
        return _json(user_view(updated, self.store, now))
