"""User directory, invite lifecycle, @handle registry, and Telegram deep-link binding."""

from __future__ import annotations

import contextlib
import hashlib
import re
import secrets
import threading
import time
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

from azure.core.exceptions import ResourceExistsError, ResourceNotFoundError

from falousi.storage.cache import DIRECTORY_CACHE_SECONDS, cache_get, cache_pop, cache_set
from falousi.storage.tables import record_storage_read

USERS_TABLE = "users"
OWNER_ID = "owner"
DEFAULT_USER_AI_CAP_USD = 5.0
TELEGRAM_LINK_MINUTES = 10
HANDLE_RE = re.compile(r"^[a-z0-9_]{3,20}$")
VALID_STATUSES = frozenset({"invited", "active", "suspended"})
_TEXT_DEFAULTS = (
    ("email", ""),
    ("clerk_id", ""),
    ("handle", ""),
    ("display_name", ""),
    ("role", "user"),
    ("status", "active"),
    ("telegram_chat_id", ""),
    ("clerk_invitation_id", ""),
    ("auto_friend_by", ""),
    ("sms_token_hash", ""),
    ("sms_token_hint", ""),
    ("created_utc", ""),
    ("updated_utc", ""),
)


def normalize_email(email: str) -> str:
    """Lowercase and trim an email address."""
    return str(email or "").strip().lower()


def normalize_handle(handle: str) -> str:
    """Strip optional leading '@' and validate `[a-z0-9_]{3,20}`."""
    cleaned = str(handle or "").strip().lstrip("@").lower()
    if not HANDLE_RE.fullmatch(cleaned):
        raise ValueError("invalid_handle")
    return cleaned


def _token_hash(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _clean_user(row: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": str(row.get("id") or row["RowKey"]),
        "ai_cap_usd": float(row.get("ai_cap_usd") or 0.0),
    }
    for key, default in _TEXT_DEFAULTS:
        out[key] = str(row.get(key) or default)
    return out


def _invite_base(existing: dict[str, Any] | None, stamp: str) -> dict[str, Any]:
    if not existing:
        return {
            "id": f"usr_{uuid4().hex[:8]}",
            "clerk_id": "",
            "handle": "",
            "display_name": "",
            "status": "invited",
            "telegram_chat_id": "",
            "clerk_invitation_id": "",
            "created_utc": stamp,
        }
    return {
        "id": existing["id"],
        "clerk_id": existing["clerk_id"],
        "handle": existing["handle"],
        "display_name": existing["display_name"],
        "status": "active" if existing["status"] == "active" else "invited",
        "telegram_chat_id": existing["telegram_chat_id"],
        "clerk_invitation_id": existing["clerk_invitation_id"],
        "created_utc": existing["created_utc"],
    }


class UserDirectory:
    """Table Storage user and index directory stored in the `users` table."""

    def __init__(self, service: Any) -> None:
        self.service = service
        self.table = service.get_table_client(USERS_TABLE)
        self._created = False
        self._lock = threading.Lock()
        self._user_cache: dict[str, tuple[float, dict[str, Any] | None]] = {}
        self._idx_cache: dict[tuple[str, str], tuple[float, dict[str, Any] | None]] = {}

    def _invalidate(self, pk: str, rk: str) -> None:
        if pk == "u":
            cache_pop(self._user_cache, rk, lock=self._lock)
        else:
            cache_pop(self._idx_cache, (pk, rk), lock=self._lock)

    def _run(self, fn: Any) -> Any:
        try:
            return fn()
        except ResourceNotFoundError:
            if self._created:
                raise
            self.service.create_table_if_not_exists(USERS_TABLE)
            self._created = True
            return fn()

    def _get(self, pk: str, rk: str) -> dict[str, Any] | None:
        if not rk:
            return None
        if pk == "u":
            hit, cached = cache_get(self._user_cache, rk, DIRECTORY_CACHE_SECONDS, self._lock)
        else:
            hit, cached = cache_get(self._idx_cache, (pk, rk), DIRECTORY_CACHE_SECONDS, self._lock)
        if hit:
            return dict(cached) if cached is not None else None
        started = time.perf_counter_ns()
        try:
            result: dict[str, Any] | None = dict(self.table.get_entity(pk, rk))
        except ResourceNotFoundError:
            result = None
        finally:
            record_storage_read(time.perf_counter_ns() - started)
        stored = dict(result) if result is not None else None
        if pk == "u":
            cache_set(self._user_cache, rk, stored, self._lock)
        else:
            cache_set(self._idx_cache, (pk, rk), stored, self._lock)
        return result

    def _upsert(self, pk: str, rk: str, fields: dict[str, Any]) -> None:
        self._run(lambda: self.table.upsert_entity({"PartitionKey": pk, "RowKey": rk} | fields))
        self._invalidate(pk, rk)

    def _delete(self, pk: str, rk: str) -> None:
        if not rk:
            return
        with contextlib.suppress(ResourceNotFoundError):
            self.table.delete_entity(pk, rk)
        self._invalidate(pk, rk)

    def get(self, user_id: str) -> dict[str, Any] | None:
        """Fetch one user by internal `user_id`."""
        row = self._get("u", user_id)
        return _clean_user(row) if row else None

    def _by_index(self, pk: str, rk: str) -> dict[str, Any] | None:
        idx = self._get(pk, rk)
        return self.get(str(idx["user_id"])) if idx else None

    def by_email(self, email: str) -> dict[str, Any] | None:
        return self._by_index("email", normalize_email(email))

    def by_handle(self, handle: str) -> dict[str, Any] | None:
        return self._by_index("handle", str(handle or "").strip().lstrip("@").lower())

    def by_clerk_id(self, clerk_id: str) -> dict[str, Any] | None:
        return self._by_index("clerk", str(clerk_id or "").strip())

    def ensure_owner(
        self,
        super_admin_email: str = "",
        allowed_chat_id: int | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Idempotently bootstrap or refresh the sole `owner` super_admin profile."""
        stamp = (now or datetime.now(UTC)).isoformat()
        cur = _clean_user(self._get("u", OWNER_ID) or {"RowKey": OWNER_ID, "display_name": "Owner"})
        email = normalize_email(super_admin_email) or cur["email"]
        tg_str = str(allowed_chat_id) if allowed_chat_id else cur["telegram_chat_id"]
        fields: dict[str, Any] = cur | {
            "id": OWNER_ID,
            "email": email,
            "role": "super_admin",
            "status": "active",
            "telegram_chat_id": tg_str,
            "ai_cap_usd": 0.0,
            "created_utc": cur["created_utc"] or stamp,
            "updated_utc": stamp,
        }
        self._upsert("u", OWNER_ID, fields)
        if email:
            self._upsert("email", email, {"user_id": OWNER_ID})
        if tg_str:
            self._upsert("tg", tg_str, {"user_id": OWNER_ID})
        return _clean_user({"RowKey": OWNER_ID} | fields)

    def resolve_clerk_login(
        self,
        clerk_id: str,
        email: str,
        now: datetime,
        super_admin_email: str = "",
        allowed_chat_id: int | None = None,
    ) -> dict[str, Any] | None:
        """Bind or look up an invited/owner user from verified Clerk claims."""
        cid = str(clerk_id or "").strip()
        norm_email = normalize_email(email)
        admin_email = normalize_email(super_admin_email)
        if not cid:
            return None
        by_cid = self.by_clerk_id(cid)
        if by_cid:
            return by_cid
        if admin_email and norm_email == admin_email:
            owner = self.ensure_owner(admin_email, allowed_chat_id, now)
            return self._bind_clerk(owner, cid, norm_email, now)
        invited = self.by_email(norm_email) if norm_email else None
        return self._bind_clerk(invited, cid, norm_email, now) if invited else None

    def _bind_clerk(
        self, user: dict[str, Any], clerk_id: str, email: str, now: datetime
    ) -> dict[str, Any]:
        status = "active" if user["status"] == "invited" else user["status"]
        patch = {
            "clerk_id": clerk_id,
            "email": email or user["email"],
            "status": status,
            "updated_utc": now.isoformat(),
        }
        self._upsert("u", user["id"], patch)
        self._upsert("clerk", clerk_id, {"user_id": user["id"]})
        if email:
            self._upsert("email", email, {"user_id": user["id"]})
        return _clean_user(user | {"RowKey": user["id"]} | patch)

    def claim_handle(
        self, user_id: str, handle: str, display_name: str, now: datetime
    ) -> dict[str, Any]:
        """Atomically claim or rename a unique `@handle` and update `display_name`."""
        cleaned = normalize_handle(handle)
        user = self.get(user_id)
        if not user:
            raise ValueError("unknown_user")
        name = str(display_name or "").strip()[:60] or cleaned
        old_handle = user["handle"]
        if old_handle != cleaned:
            try:
                self._run(
                    lambda: self.table.create_entity(
                        {"PartitionKey": "handle", "RowKey": cleaned, "user_id": user_id}
                    )
                )
                self._invalidate("handle", cleaned)
            except ResourceExistsError as err:
                self._invalidate("handle", cleaned)
                holder = self._get("handle", cleaned)
                if not holder or holder.get("user_id") != user_id:
                    raise ValueError("handle_taken") from err
            if old_handle:
                self._delete("handle", old_handle)
        patch = {"handle": cleaned, "display_name": name, "updated_utc": now.isoformat()}
        self._upsert("u", user_id, patch)
        return _clean_user(user | {"RowKey": user_id} | patch)

    def create_invite(
        self,
        email: str,
        now: datetime,
        *,
        ai_cap_usd: float = DEFAULT_USER_AI_CAP_USD,
        auto_friend_by: str = "",
        clerk_invitation_id: str = "",
    ) -> dict[str, Any]:
        """Register or refresh an invited email before or alongside Clerk invitation."""
        norm_email = normalize_email(email)
        if not norm_email or "@" not in norm_email:
            raise ValueError("invalid_email")
        existing = self.by_email(norm_email)
        if existing and existing["role"] == "super_admin":
            raise ValueError("super_admin")
        stamp = now.isoformat()
        base = _invite_base(existing, stamp)
        user_id = base["id"]
        fields: dict[str, Any] = base | {
            "email": norm_email,
            "role": "user",
            "ai_cap_usd": max(0.0, float(ai_cap_usd)),
            "clerk_invitation_id": clerk_invitation_id or base["clerk_invitation_id"],
            "auto_friend_by": auto_friend_by,
            "updated_utc": stamp,
        }
        self._upsert("u", user_id, fields)
        self._upsert("email", norm_email, {"user_id": user_id})
        return _clean_user({"RowKey": user_id} | fields)

    def revoke_invite(self, user_id: str) -> dict[str, Any] | None:
        """Delete a pending invitation; refuses active users and `super_admin`."""
        if user_id == OWNER_ID:
            raise ValueError("super_admin")
        user = self.get(user_id)
        if not user:
            return None
        if user["role"] == "super_admin":
            raise ValueError("super_admin")
        if user["status"] != "invited":
            raise ValueError("already_active")
        self._delete("email", user["email"])
        self._delete("u", user_id)
        return user

    def update_user(
        self,
        user_id: str,
        *,
        status: str | None = None,
        ai_cap_usd: float | None = None,
        now: datetime,
    ) -> dict[str, Any]:
        """Update an invited/active user's status or monthly AI cap; `super_admin` is immutable."""
        user = self.get(user_id)
        if not user:
            raise ValueError("unknown_user")
        if user_id == OWNER_ID or user["role"] == "super_admin":
            raise ValueError("super_admin")
        patch: dict[str, Any] = {"updated_utc": now.isoformat()}
        if status is not None:
            if status not in VALID_STATUSES:
                raise ValueError("invalid_status")
            patch["status"] = status
        if ai_cap_usd is not None:
            if float(ai_cap_usd) < 0:
                raise ValueError("invalid_cap")
            patch["ai_cap_usd"] = round(float(ai_cap_usd), 2)
        self._upsert("u", user_id, patch)
        return _clean_user(user | {"RowKey": user_id} | patch)

    def create_telegram_link_token(self, user_id: str, now: datetime) -> str:
        """Issue a 10-minute single-use token whose SHA-256 hash is stored in `users`."""
        if not self.get(user_id):
            raise ValueError("unknown_user")
        raw = secrets.token_urlsafe(18)
        expires = (now + timedelta(minutes=TELEGRAM_LINK_MINUTES)).isoformat()
        self._upsert("tglink", _token_hash(raw), {"user_id": user_id, "expires_utc": expires})
        return raw

    def _rebind_telegram_chat(
        self, user: dict[str, Any], chat_str: str, now: datetime
    ) -> dict[str, Any] | None:
        prev_holder = self._get("tg", chat_str)
        if prev_holder and prev_holder.get("user_id") == OWNER_ID:
            return None
        if prev_holder and prev_holder.get("user_id") != user["id"]:
            self._upsert(
                "u",
                str(prev_holder["user_id"]),
                {"telegram_chat_id": "", "updated_utc": now.isoformat()},
            )
        if user["telegram_chat_id"] and user["telegram_chat_id"] != chat_str:
            self._delete("tg", user["telegram_chat_id"])
        patch = {"telegram_chat_id": chat_str, "updated_utc": now.isoformat()}
        self._upsert("u", user["id"], patch)
        self._upsert("tg", chat_str, {"user_id": user["id"]})
        return _clean_user(user | {"RowKey": user["id"]} | patch)

    def consume_telegram_link_token(
        self,
        raw_token: str,
        chat_id: int,
        now: datetime,
        allowed_chat_id: int | None = None,
    ) -> dict[str, Any] | None:
        """Redeem a deep-link token and bind `chat_id` to the user; protects owner's chat."""
        if not raw_token or (allowed_chat_id and chat_id == allowed_chat_id):
            return None
        digest = _token_hash(raw_token.strip())
        link = self._get("tglink", digest)
        if not link:
            return None
        self._delete("tglink", digest)
        if datetime.fromisoformat(str(link["expires_utc"])) <= now:
            return None
        user = self.get(str(link["user_id"]))
        if not user or user["status"] != "active" or user["role"] == "super_admin":
            return None
        return self._rebind_telegram_chat(user, str(chat_id), now)

    def unlink_telegram(self, user_id: str, now: datetime) -> dict[str, Any]:
        """Remove a non-owner user's Telegram chat binding."""
        user = self.get(user_id)
        if not user:
            raise ValueError("unknown_user")
        if user_id == OWNER_ID or user["role"] == "super_admin":
            raise ValueError("super_admin")
        if user["telegram_chat_id"]:
            self._delete("tg", user["telegram_chat_id"])
        patch = {"telegram_chat_id": "", "updated_utc": now.isoformat()}
        self._upsert("u", user_id, patch)
        return _clean_user(user | {"RowKey": user_id} | patch)

    def by_telegram_chat(
        self, chat_id: int, allowed_chat_id: int | None = None
    ) -> dict[str, Any] | None:
        """Resolve an inbound Telegram `chat_id` to an active user in O(1)."""
        if allowed_chat_id and chat_id == allowed_chat_id:
            return self.get(OWNER_ID) or self.ensure_owner(allowed_chat_id=allowed_chat_id)
        idx = self._get("tg", str(chat_id))
        if not idx:
            return None
        user = self.get(str(idx["user_id"]))
        return user if (user and user["status"] == "active") else None

    def rotate_sms_token(self, user_id: str, now: datetime) -> tuple[str, dict[str, Any]]:
        """Generate/rotate a personal SMS API key; stores only its SHA-256 hash."""
        user = self.get(user_id)
        if not user and user_id == OWNER_ID:
            user = self.ensure_owner(now=now)
        if not user:
            raise ValueError("unknown_user")
        if user["sms_token_hash"]:
            self._delete("sms", user["sms_token_hash"])
        raw = f"fls_sms_{secrets.token_urlsafe(24)}"
        digest = _token_hash(raw)
        hint = f"{raw[:12]}…{raw[-4:]}"
        patch = {
            "sms_token_hash": digest,
            "sms_token_hint": hint,
            "updated_utc": now.isoformat(),
        }
        self._upsert("u", user_id, patch)
        self._upsert("sms", digest, {"user_id": user_id})
        return raw, _clean_user(user | {"RowKey": user_id} | patch)

    def revoke_sms_token(self, user_id: str, now: datetime) -> dict[str, Any]:
        """Revoke the user's personal SMS API key."""
        user = self.get(user_id)
        if not user:
            raise ValueError("unknown_user")
        if user["sms_token_hash"]:
            self._delete("sms", user["sms_token_hash"])
        patch = {"sms_token_hash": "", "sms_token_hint": "", "updated_utc": now.isoformat()}
        self._upsert("u", user_id, patch)
        return _clean_user(user | {"RowKey": user_id} | patch)

    def by_sms_token(self, raw_token: str) -> dict[str, Any] | None:
        """Resolve an `X-SMS-Secret` token to an active user in O(1)."""
        cleaned = str(raw_token or "").strip()
        if not cleaned:
            return None
        idx = self._get("sms", _token_hash(cleaned))
        if not idx:
            return None
        user = self.get(str(idx["user_id"]))
        return user if (user and user["status"] == "active") else None

    def list_users(self) -> list[dict[str, Any]]:
        """List all user records (`owner` first, then newest first)."""
        started = time.perf_counter_ns()
        try:
            rows = [_clean_user(dict(r)) for r in self.table.query_entities("PartitionKey eq 'u'")]
        except ResourceNotFoundError:
            return []
        finally:
            record_storage_read(time.perf_counter_ns() - started)
        return sorted(rows, key=lambda u: (0 if u["id"] == OWNER_ID else 1, u["created_utc"]))
