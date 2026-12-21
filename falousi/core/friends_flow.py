"""Friend matching, disambiguation prompts, and cross-user split proposals in Core."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any
from uuid import uuid4

from falousi.core.shared import PERSON_KINDS, SPENDING_KINDS, _CoreBase, _involves_people
from falousi.domain import dates, friends_match, policy
from falousi.storage.store import transaction_row


def _iter_person_slots(
    items: list[dict[str, Any]],
) -> list[tuple[dict[str, Any], str, str, str, str, int, str, int | None]]:
    """Return uniform descriptors for every unresolved/candidate person slot in `items`."""
    slots: list[tuple[dict[str, Any], str, str, str, str, int, str, int | None]] = []
    for idx, item in enumerate(items):
        for o_idx, other in enumerate(item.get("others") or []):
            slots.append(
                (
                    other,
                    "friend_user_id",
                    "friend_handle",
                    "friend_resolved",
                    "person",
                    idx,
                    "others",
                    o_idx,
                )
            )
        if item.get("paid_by"):
            slots.append(
                (
                    item,
                    "paid_by_friend_id",
                    "paid_by_friend_handle",
                    "paid_by_resolved",
                    "paid_by",
                    idx,
                    "paid_by",
                    None,
                )
            )
        if item.get("kind") in PERSON_KINDS and item.get("person"):
            slots.append(
                (
                    item,
                    "person_friend_id",
                    "person_friend_handle",
                    "person_resolved",
                    "person",
                    idx,
                    "person",
                    None,
                )
            )
    return slots


def _assign_friend_slot(
    target: dict[str, Any],
    keys: tuple[str, str, str, str],
    chosen: dict[str, Any],
) -> None:
    id_key, handle_key, done_key, name_key = keys
    fid = str(chosen.get("friend_id") or chosen.get("id") or "")
    handle = str(chosen.get("handle") or "")
    display = str(chosen.get("display_name") or "").strip()
    target[id_key] = fid
    target[handle_key] = handle
    target[done_key] = True
    cur_name = str(target.get(name_key) or "").strip()
    if cur_name.startswith("@"):
        target[name_key] = display or f"@{handle}"


def _choice_dicts(cands: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "id": str(c.get("friend_id") or c.get("id") or ""),
            "handle": str(c.get("handle") or ""),
            "display_name": str(c.get("display_name") or ""),
            "label": friends_match.friend_choice_label(c),
        }
        for c in cands
    ]


def _resolve_share_friend_id(
    other: dict[str, Any], people_by_key: dict[str, dict[str, Any]]
) -> str:
    if other.get("friend_user_id"):
        return str(other["friend_user_id"])
    raw_name = str(other.get("person") or "")
    pk = policy.normalize(raw_name) or raw_name
    return str((people_by_key.get(pk) or {}).get("friend_user_id") or "")


def _split_payload(row: dict[str, Any], to_uid: str, share_pt: int) -> dict[str, Any]:
    return {
        "to_user_id": to_uid,
        "source_row_key": row["RowKey"],
        "date": row["date"],
        "time": row.get("time", ""),
        "total_pt": int(row["amount_pt"]),
        "share_pt": share_pt,
        "note": row.get("note", ""),
        "merchant": row.get("merchant", ""),
        "category": row.get("category", ""),
    }


def _payer_label(payload: dict[str, Any]) -> str:
    from_handle = str(payload.get("from_handle") or "")
    fallback = f"@{from_handle}" if from_handle else str(payload.get("from_user_id") or "")
    return str(payload.get("from_name") or "").strip() or fallback


class FriendsFlowMixin(_CoreBase):
    """Resolve Friends inside Core flows and sync accepted cross-user splits."""

    def _friends_list(self) -> list[dict[str, Any]]:
        if self._friends_provider is None:
            return []
        return list(self._friends_provider() or [])

    def _find_linked_person(self, friend_user_id: str, friend_handle: str) -> str:
        for row in self.store.rows("people"):
            if row.get("friend_user_id") == friend_user_id:
                if friend_handle and row.get("friend_handle") != friend_handle:
                    self.store.merge("people", row["RowKey"], {"friend_handle": friend_handle})
                return str(row["RowKey"])
        return ""

    def _person_for_friend(
        self, name: str, friend_user_id: str = "", friend_handle: str = ""
    ) -> str:
        """Return/create a `people` row linked to `friend_user_id` without splitting duplicates."""
        existing_linked = (
            self._find_linked_person(friend_user_id, friend_handle) if friend_user_id else ""
        )
        if existing_linked:
            return existing_linked
        key = policy.normalize(name) or friend_handle or friend_user_id
        existing = self.store.get("people", key)
        patch: dict[str, Any] = {} if existing else {"name": name}
        if friend_user_id and not (existing or {}).get("friend_user_id"):
            patch |= {"friend_user_id": friend_user_id, "friend_handle": friend_handle}
        if patch:
            self.store.merge("people", key, patch)
        return key

    def _resolve_items_friends(
        self, items: list[dict[str, Any]], *, allow_ambiguous: bool = True
    ) -> dict[str, Any] | None:
        friends = self._friends_list()
        if not friends:
            return None
        people_rows = self.store.rows("people")
        for slot in _iter_person_slots(items):
            target, id_key, handle_key, done_key, name_key, idx, field, o_idx = slot
            if target.get(id_key) or target.get(done_key):
                continue
            spoken = str(target.get(name_key) or "").strip()
            hit, cands = friends_match.match_friend(spoken, friends, people_rows)
            if hit is not None:
                _assign_friend_slot(target, (id_key, handle_key, done_key, name_key), hit)
            elif cands and allow_ambiguous:
                return {
                    "item_idx": idx,
                    "field": field,
                    "other_idx": o_idx,
                    "spoken": spoken,
                    "choices": _choice_dicts(cands),
                }
            elif not cands:
                target[done_key] = True
        return None

    def _maybe_ask_friend(
        self,
        entry: dict[str, Any],
        prev_action: str,
        needs_confirm: bool,
        now: datetime,
    ) -> str | None:
        ambig = self._resolve_items_friends(entry.get("items") or [], allow_ambiguous=True)
        if not ambig:
            return None
        entry["action"] = "friend"
        entry["friend_prev_action"] = prev_action
        entry["friend_choices"] = ambig["choices"]
        entry["friend_target"] = {
            "item_idx": ambig["item_idx"],
            "field": ambig["field"],
            "other_idx": ambig["other_idx"],
            "spoken": ambig["spoken"],
        }
        entry["needs_confirm"] = needs_confirm
        return self._ask(entry, now)

    def _finish_pending_or_commit(
        self, pending: dict[str, Any], needs_confirm: bool, now: datetime
    ) -> str:
        asked = self._maybe_ask_friend(pending, pending["action"], needs_confirm, now)
        if asked:
            return asked
        if needs_confirm:
            return self._ask(pending, now)
        self.store.delete("state", "pending")
        return self._commit(pending, now)

    def _resolve_friend_choice(
        self, pending: dict[str, Any], chosen: dict[str, Any], now: datetime
    ) -> str:
        meta = pending.get("friend_target") or {}
        items = pending.get("items") or []
        coord = (
            int(meta.get("item_idx") or 0),
            meta.get("field") or "others",
            meta.get("other_idx"),
        )
        for slot in _iter_person_slots(items):
            if (slot[5], slot[6], slot[7]) == coord:
                _assign_friend_slot(slot[0], (slot[1], slot[2], slot[3], slot[4]), chosen)
                break
        prev_action = pending.pop("friend_prev_action", "add")
        needs_confirm = bool(pending.pop("needs_confirm", False))
        pending.pop("friend_choices", None)
        pending.pop("friend_target", None)
        pending["action"] = prev_action
        return self._finish_pending_or_commit(
            pending, needs_confirm or _involves_people(items), now
        )

    def _emit_friend_splits(
        self,
        stored_rows: list[dict[str, Any]],
        row_items: list[dict[str, Any] | None],
        now: datetime,
    ) -> None:
        if not callable(self._on_friend_split):
            return
        people_by_key = {r["RowKey"]: r for r in self.store.rows("people")}
        for row, src_item in zip(stored_rows, row_items, strict=True):
            if not self._is_splittable_row(row):
                continue
            self._emit_row_friend_splits(row, src_item or {}, people_by_key, now)

    @staticmethod
    def _is_splittable_row(row: dict[str, Any]) -> bool:
        return (
            row.get("kind") in SPENDING_KINDS
            and int(row.get("amount_pt") or 0) > 0
            and row.get("source") != "friend_split"
        )

    def _emit_row_friend_splits(
        self,
        row: dict[str, Any],
        src_item: dict[str, Any],
        people_by_key: dict[str, dict[str, Any]],
        now: datetime,
    ) -> None:
        for other in src_item.get("others") or []:
            share_pt = int(other.get("pt") or 0)
            if other.get("paid") or share_pt <= 0:
                continue
            fid = _resolve_share_friend_id(other, people_by_key)
            if fid:
                self._on_friend_split(_split_payload(row, fid, share_pt), now)

    def apply_friend_split(self, payload: dict[str, Any], now: datetime) -> dict[str, Any] | None:
        """Create the mirrored `paid_by` expense row when a recipient accepts a split proposal."""
        share_pt = int(payload.get("share_pt") or 0)
        if share_pt <= 0:
            raise ValueError("invalid share")
        claim_key = str(payload.get("source_row_key") or uuid4().hex[:8])
        if not self.store.claim("friend_split", claim_key):
            return None
        self._config()
        payer_name = _payer_label(payload)
        payer_key = self._person_for_friend(
            payer_name,
            friend_user_id=str(payload.get("from_user_id") or ""),
            friend_handle=str(payload.get("from_handle") or ""),
        )
        merchant = str(payload.get("merchant") or "")[:80]
        resolved_m = self.resolve_merchant(merchant, allow_llm=False) if merchant else {}
        matched_m = resolved_m.get("row")
        doc = transaction_row(
            now,
            uuid4().hex[:8],
            date=str(payload.get("date") or dates.local_date(now)),
            time=str(payload.get("time") or dates.local_time(now.isoformat())),
            amount_pt=0,
            my_share_pt=share_pt,
            shares=json.dumps([{"person": payer_key, "pt": -share_pt}], ensure_ascii=False),
            kind="free",
            note=str(payload.get("note") or payer_name)[:80],
            merchant=matched_m["name"] if matched_m else merchant,
            merchant_key=(
                matched_m["RowKey"]
                if matched_m
                else (policy.merchant_key(merchant) if merchant else "")
            ),
            merchant_id=matched_m["RowKey"] if matched_m else "",
            source="friend_split",
            channel="web",
            account=self.default_account(),
            message_id=f"fs-{claim_key[:16]}",
        )
        self.store.add_transactions([doc])
        return doc

    def decide_friend_request(self, from_user_id: str, approved: bool, now: datetime) -> None:
        if callable(self._on_friend_request_decision) and from_user_id:
            self._on_friend_request_decision(from_user_id, approved, now)
