"""Friends API routes: list, request by @handle, accept/reject, remove, and link People."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from urllib.parse import unquote

from falousi import proposals
from falousi.api.helpers import Invalid, Response, _ApiHost, _empty, _json, _text
from falousi.domain import messages
from falousi.storage.users import normalize_handle


def _parse_clean_handle(body: bytes, parse_body: Any) -> str:
    data = parse_body(body)
    try:
        return normalize_handle(str(data.get("handle") or ""))
    except ValueError as err:
        raise Invalid("handle") from err


def _friend_request_info(me: dict[str, Any]) -> tuple[dict[str, Any], str]:
    from_name = str(me.get("display_name") or me.get("handle") or me["id"])
    from_handle = str(me.get("handle") or "")
    reason = messages.FRIEND_REQUEST_PROMPT.format(name=from_name, handle=from_handle or me["id"])
    payload = {
        "from_user_id": me["id"],
        "from_handle": from_handle,
        "from_display_name": from_name,
    }
    return payload, reason


class FriendsRoutesMixin(_ApiHost):
    """HTTP endpoints for Friends connections, requests, and People linking."""

    def _my_friends(self) -> list[dict[str, Any]]:
        return (
            self.friends.list_friends(self.current_user["id"], users=self.users)
            if self.friends
            else []
        )

    def _set_proposal_status(self, proposal_id: str, status: str) -> None:
        row = self.store.get("proposals", proposal_id) if proposal_id else None
        if row and row.get("status") == "open":
            self.store.merge("proposals", proposal_id, {"status": status})

    def friends_list(self, **_: Any) -> Response:
        uid = self.current_user["id"]
        if not self.friends:
            return _json({"friends": [], "incoming": [], "outgoing": []})
        return _json(
            {
                "friends": self._my_friends(),
                "incoming": self.friends.list_incoming(uid),
                "outgoing": self.friends.list_outgoing(uid),
            }
        )

    def request_friend(self, *, body: bytes, now: datetime, **_: Any) -> Response:
        if not self.friends or not self.users:
            raise Invalid("friends_unavailable")
        clean_handle = _parse_clean_handle(body, self._body)
        target = self.users.by_handle(clean_handle)
        if not target or target.get("status") != "active":
            return _json({"error": "not_found"}, 404)
        me = self.current_user
        recipient_store = self.root_store.for_user(target["id"])
        payload, reason = _friend_request_info(me)
        pid = proposals.save(recipient_store, "friend_request", payload, reason, "", now)
        try:
            req = self.friends.create_request(me, target, pid, now)
        except ValueError as err:
            recipient_store.delete("proposals", pid)
            raise Invalid(str(err)) from err
        if callable(self.notify_user):
            self.notify_user(target["id"], reason, reply_markup=messages.proposal_buttons(pid))
        return _json({"ok": True, "proposal_id": pid, "request": req})

    def accept_friend_request(self, from_uid: str, *, now: datetime, **_: Any) -> Response:
        if not self.friends or not self.users:
            raise Invalid("friends_unavailable")
        req = self.friends.accept_request(self.current_user["id"], from_uid, self.users, now)
        if not req:
            return _empty(404)
        self._set_proposal_status(req.get("proposal_id", ""), "approved")
        return _json({"ok": True})

    def reject_friend_request(self, from_uid: str, **_: Any) -> Response:
        if not self.friends:
            raise Invalid("friends_unavailable")
        req = self.friends.reject_request(self.current_user["id"], from_uid)
        if not req:
            return _empty(404)
        self._set_proposal_status(req.get("proposal_id", ""), "rejected")
        return _json({"ok": True})

    def delete_friend(self, friend_id: str, **_: Any) -> Response:
        if not self.friends:
            raise Invalid("friends_unavailable")
        self.friends.remove_friend(self.current_user["id"], friend_id)
        for row in self.store.rows("people"):
            if row.get("friend_user_id") == friend_id:
                self.store.merge(
                    "people", row["RowKey"], {"friend_user_id": "", "friend_handle": ""}
                )
        return _json({"ok": True})

    def _unlink_person_friend(
        self, uid: str, resolved_key: str, person_row: dict[str, Any]
    ) -> None:
        prev_fid = str(person_row.get("friend_user_id") or "")
        self.store.merge("people", resolved_key, {"friend_user_id": "", "friend_handle": ""})
        if prev_fid and self.friends:
            self.friends.link_people_key(uid, prev_fid, "")

    def link_person_friend(self, key: str, *, body: bytes, **_: Any) -> Response:
        resolved_key = key if self.store.get("people", key) else unquote(key)
        person_row = self.store.get("people", resolved_key)
        if not person_row:
            return _empty(404)
        friend_id = _text(self._body(body).get("friend_id", ""), "friend_id", 64)
        uid = self.current_user["id"]
        if not friend_id:
            self._unlink_person_friend(uid, resolved_key, person_row)
            return _json({"ok": True})
        friend = self.friends.get_friend(uid, friend_id) if self.friends else None
        if not friend:
            raise Invalid("not_friend" if self.friends else "friends_unavailable")
        self.store.merge(
            "people",
            resolved_key,
            {"friend_user_id": friend_id, "friend_handle": friend.get("handle", "")},
        )
        self.friends.link_people_key(uid, friend_id, resolved_key)
        return _json({"ok": True})
