"""Super Admin user management, Clerk invitations, and per-user AI cap routes."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from falousi.api.auth_routes import user_view
from falousi.api.clerk_client import ClerkApiError
from falousi.api.helpers import Invalid, Response, _ApiHost, _empty, _json
from falousi.llm import usage
from falousi.storage.users import DEFAULT_USER_AI_CAP_USD, normalize_email


def _parse_ai_cap(raw: Any) -> float:
    try:
        cap = round(float(raw), 2)
    except (TypeError, ValueError) as err:
        raise Invalid("ai_cap_usd") from err
    if cap < 0 or cap > 500:
        raise Invalid("ai_cap_usd")
    return cap


def _admin_user_row(row: dict[str, Any], root_store: Any, now: datetime) -> dict[str, Any]:
    base = user_view(row, root_store.for_user(row["id"]), now)
    base.pop("needs_onboarding", None)
    return base | {
        "auto_friend_by": row.get("auto_friend_by", ""),
        "created_utc": row.get("created_utc", ""),
    }


class AdminRoutesMixin(_ApiHost):
    """Super Admin endpoints (`/api/admin/*`) — enforced at router level to `super_admin` only."""

    def admin_users(self, *, now: datetime, **_: Any) -> Response:
        rows = self.users.list_users() if self.users else [self.current_user]
        owner_store = self.root_store.for_user("owner")
        return _json(
            {
                "users": [_admin_user_row(row, self.root_store, now) for row in rows],
                "global_ai_used_usd": round(usage.month_usd(owner_store, now), 4),
                "global_ai_cap_usd": usage.cap_usd(),
            }
        )

    def _send_clerk_invite(self, email: str) -> tuple[str, Response | None]:
        if not self.clerk_client:
            return "", None
        try:
            created = self.clerk_client.create_invitation(email)
            return str(created.get("id") or ""), None
        except ClerkApiError as err:
            return "", _json({"error": f"clerk_{err.status_code}"}, 502)

    def admin_create_invite(self, *, body: bytes, now: datetime, **_: Any) -> Response:
        if not self.users:
            raise Invalid("users_unavailable")
        data = self._body(body)
        email = normalize_email(str(data.get("email") or ""))
        if not email or "@" not in email:
            raise Invalid("email")
        cap = _parse_ai_cap(data.get("ai_cap_usd", DEFAULT_USER_AI_CAP_USD))
        auto_friend_by = "owner" if bool(data.get("auto_friend", True)) else ""
        clerk_inv_id, err_resp = self._send_clerk_invite(email)
        if err_resp is not None:
            return err_resp
        try:
            invited = self.users.create_invite(
                email,
                now,
                ai_cap_usd=cap,
                auto_friend_by=auto_friend_by,
                clerk_invitation_id=clerk_inv_id,
            )
        except ValueError as err:
            raise Invalid(str(err)) from err
        row_json = _admin_user_row(invited, self.root_store, now)
        return _json(row_json | {"clerk_invitation_id": clerk_inv_id})

    def admin_revoke_invite(self, user_id: str, **_: Any) -> Response:
        if not self.users:
            raise Invalid("users_unavailable")
        existing = self.users.get(user_id)
        if not existing:
            return _empty(404)
        if existing.get("role") == "super_admin":
            return _empty(403)
        if existing.get("status") != "invited":
            raise Invalid("already_active")
        if self.clerk_client and existing.get("clerk_invitation_id"):
            try:
                self.clerk_client.revoke_invitation(existing["clerk_invitation_id"])
            except ClerkApiError as err:
                return _json({"error": f"clerk_{err.status_code}"}, 502)
        self.users.revoke_invite(user_id)
        return _json({"ok": True})

    def admin_patch_user(self, user_id: str, *, body: bytes, now: datetime, **_: Any) -> Response:
        if not self.users:
            raise Invalid("users_unavailable")
        if user_id == "owner":
            return _empty(403)
        if not self.users.get(user_id):
            return _empty(404)
        data = self._body(body)
        status = data.get("status")
        if status is not None and status not in ("active", "suspended"):
            raise Invalid("status")
        cap = (
            _parse_ai_cap(data["ai_cap_usd"])
            if ("ai_cap_usd" in data and data["ai_cap_usd"] is not None)
            else None
        )
        try:
            updated = self.users.update_user(user_id, status=status, ai_cap_usd=cap, now=now)
        except ValueError as err:
            return _empty(403) if str(err) == "super_admin" else _json({"error": str(err)}, 400)
        return _json(_admin_user_row(updated, self.root_store, now))
