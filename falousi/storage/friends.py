"""Friends graph storage, pending friend requests, and People linking."""

from __future__ import annotations

import contextlib
import threading
import time
from datetime import datetime
from typing import Any

from azure.core.exceptions import ResourceNotFoundError

from falousi.storage.cache import DIRECTORY_CACHE_SECONDS, cache_get, cache_pop, cache_set
from falousi.storage.tables import record_storage_read

FRIENDS_TABLE = "friends"
_REQUEST_KEYS = (
    "from_user_id",
    "to_user_id",
    "from_handle",
    "from_display_name",
    "to_handle",
    "to_display_name",
    "proposal_id",
    "created_utc",
)


def _str_map(row: dict[str, Any], keys: tuple[str, ...]) -> dict[str, Any]:
    return {key: str(row.get(key) or "") for key in keys}


def _friend_view(row: dict[str, Any], profile: dict[str, Any] | None = None) -> dict[str, Any]:
    base = _str_map(row, ("user_id", "people_key", "created_utc"))
    fid = row.get("friend_id") or row["RowKey"]
    prof = profile or {}
    handle = prof.get("handle") or row.get("handle") or ""
    display = prof.get("display_name") or row.get("display_name") or ""
    return base | {"friend_id": str(fid), "handle": str(handle), "display_name": str(display)}


def _request_view(row: dict[str, Any]) -> dict[str, Any]:
    return _str_map(row, _REQUEST_KEYS)


class FriendDirectory:
    """Bidirectional friends graph and requests stored in the `friends` table."""

    def __init__(self, service: Any) -> None:
        self.service = service
        self.table = service.get_table_client(FRIENDS_TABLE)
        self._created = False
        self._lock = threading.Lock()
        self._friends_cache: dict[tuple[str, str] | str, tuple[float, Any]] = {}

    def _run(self, fn: Any) -> Any:
        try:
            return fn()
        except ResourceNotFoundError:
            if self._created:
                raise
            self.service.create_table_if_not_exists(FRIENDS_TABLE)
            self._created = True
            return fn()

    def _get(self, pk: str, rk: str) -> dict[str, Any] | None:
        if not pk or not rk:
            return None
        key = (pk, rk)
        hit, cached = cache_get(self._friends_cache, key, DIRECTORY_CACHE_SECONDS, self._lock)
        if hit:
            return dict(cached) if cached is not None else None
        started = time.perf_counter_ns()
        try:
            result: dict[str, Any] | None = dict(self.table.get_entity(pk, rk))
        except ResourceNotFoundError:
            result = None
        finally:
            record_storage_read(time.perf_counter_ns() - started)
        cache_set(
            self._friends_cache, key, dict(result) if result is not None else None, self._lock
        )
        return result

    def _query(self, pk: str) -> list[dict[str, Any]]:
        hit, cached = cache_get(self._friends_cache, pk, DIRECTORY_CACHE_SECONDS, self._lock)
        if hit and cached is not None:
            return [dict(r) for r in cached]
        started = time.perf_counter_ns()
        try:
            rows = [dict(r) for r in self.table.query_entities(f"PartitionKey eq '{pk}'")]
        except ResourceNotFoundError:
            rows = []
        finally:
            record_storage_read(time.perf_counter_ns() - started)
        cache_set(self._friends_cache, pk, [dict(r) for r in rows], self._lock)
        return rows

    def _upsert(self, pk: str, rk: str, fields: dict[str, Any]) -> None:
        self._run(lambda: self.table.upsert_entity({"PartitionKey": pk, "RowKey": rk} | fields))
        cache_pop(self._friends_cache, (pk, rk), pk, lock=self._lock)

    def _delete(self, pk: str, rk: str) -> None:
        if pk and rk:
            with contextlib.suppress(ResourceNotFoundError):
                self.table.delete_entity(pk, rk)
            cache_pop(self._friends_cache, (pk, rk), pk, lock=self._lock)

    def get_friend(self, user_id: str, friend_id: str) -> dict[str, Any] | None:
        row = self._get(f"fr:{user_id}", friend_id)
        return _friend_view(row) if row else None

    def is_friend(self, u1_id: str, u2_id: str) -> bool:
        return bool(u1_id and u2_id and self._get(f"fr:{u1_id}", u2_id) is not None)

    def list_friends(self, user_id: str, users: Any = None) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for row in self._query(f"fr:{user_id}"):
            fid = str(row.get("friend_id") or row["RowKey"])
            prof = users.get(fid) if users else None
            if prof and prof.get("status") == "suspended":
                continue
            out.append(_friend_view(row, prof))
        return sorted(out, key=lambda f: ((f["display_name"] or f["handle"]).lower(), f["handle"]))

    def list_incoming(self, user_id: str) -> list[dict[str, Any]]:
        reqs = (_request_view(r) for r in self._query(f"req:{user_id}"))
        return sorted(reqs, key=lambda r: r["created_utc"], reverse=True)

    def list_outgoing(self, user_id: str) -> list[dict[str, Any]]:
        reqs = (_request_view(r) for r in self._query(f"sent:{user_id}"))
        return sorted(reqs, key=lambda r: r["created_utc"], reverse=True)

    def _write_side(self, uid: str, peer: dict[str, Any], stamp: str) -> None:
        existing = self._get(f"fr:{uid}", peer["id"]) or {}
        handle = str(peer.get("handle") or "")
        display = str(peer.get("display_name") or handle)
        self._upsert(
            f"fr:{uid}",
            peer["id"],
            {
                "user_id": uid,
                "friend_id": peer["id"],
                "handle": handle,
                "display_name": display,
                "people_key": str(existing.get("people_key") or ""),
                "created_utc": str(existing.get("created_utc") or stamp),
            },
        )

    def _clear_requests_between(self, u1_id: str, u2_id: str) -> None:
        for pk, rk in (
            (f"req:{u1_id}", u2_id),
            (f"sent:{u2_id}", u1_id),
            (f"req:{u2_id}", u1_id),
            (f"sent:{u1_id}", u2_id),
        ):
            self._delete(pk, rk)

    def connect_friends(self, u1_id: str, u2_id: str, users: Any, now: datetime) -> bool:
        """Idempotently establish bidirectional friendship between `u1_id` and `u2_id`."""
        if not u1_id or not u2_id or u1_id == u2_id or users is None:
            return False
        u1 = users.get(u1_id)
        u2 = users.get(u2_id)
        if not u1 or not u2:
            return False
        if u1.get("status") == "suspended" or u2.get("status") == "suspended":
            return False
        stamp = now.isoformat()
        self._write_side(u1_id, u2, stamp)
        self._write_side(u2_id, u1, stamp)
        self._clear_requests_between(u1_id, u2_id)
        return True

    def _validate_new_request(self, from_id: str, to_id: str) -> None:
        if from_id == to_id:
            raise ValueError("self_friend")
        if self.is_friend(from_id, to_id):
            raise ValueError("already_friends")
        if self._get(f"req:{to_id}", from_id) or self._get(f"req:{from_id}", to_id):
            raise ValueError("already_requested")

    def create_request(
        self,
        from_user: dict[str, Any],
        to_user: dict[str, Any],
        proposal_id: str,
        now: datetime,
    ) -> dict[str, Any]:
        """Record a pending friend request; refuses self, duplicates, and existing friends."""
        from_id, to_id = from_user["id"], to_user["id"]
        self._validate_new_request(from_id, to_id)
        payload = {
            "from_user_id": from_id,
            "to_user_id": to_id,
            "from_handle": str(from_user.get("handle") or ""),
            "from_display_name": str(
                from_user.get("display_name") or from_user.get("handle") or from_id
            ),
            "to_handle": str(to_user.get("handle") or ""),
            "to_display_name": str(to_user.get("display_name") or to_user.get("handle") or to_id),
            "proposal_id": proposal_id,
            "created_utc": now.isoformat(),
        }
        self._upsert(f"req:{to_id}", from_id, payload)
        self._upsert(f"sent:{from_id}", to_id, payload)
        return payload

    def accept_request(
        self, to_user_id: str, from_user_id: str, users: Any, now: datetime
    ) -> dict[str, Any] | None:
        row = self._get(f"req:{to_user_id}", from_user_id)
        if not row:
            return None
        self.connect_friends(to_user_id, from_user_id, users, now)
        return _request_view(row)

    def reject_request(self, to_user_id: str, from_user_id: str) -> dict[str, Any] | None:
        row = self._get(f"req:{to_user_id}", from_user_id)
        if not row:
            return None
        self._delete(f"req:{to_user_id}", from_user_id)
        self._delete(f"sent:{from_user_id}", to_user_id)
        return _request_view(row)

    def remove_friend(self, u1_id: str, u2_id: str) -> None:
        self._delete(f"fr:{u1_id}", u2_id)
        self._delete(f"fr:{u2_id}", u1_id)

    def link_people_key(self, user_id: str, friend_id: str, people_key: str) -> None:
        if self._get(f"fr:{user_id}", friend_id) is None:
            return
        self._upsert(f"fr:{user_id}", friend_id, {"people_key": people_key})
