"""Pure Friend matching, @handle mention extraction, and choice disambiguation."""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

from falousi.domain import policy

MENTION_RE = re.compile(r"(?:^|[\s،,(\[])@([a-zA-Z0-9_]{3,20})")
_HANDLE_SHAPE = re.compile(r"^[a-z0-9_]{3,20}$")
_ORDINAL_KEYS = {
    "1": 0,
    "الاول": 0,
    "اول": 0,
    "first": 0,
    "2": 1,
    "التاني": 1,
    "تاني": 1,
    "الثاني": 1,
    "second": 1,
    "3": 2,
    "التالت": 2,
    "تالت": 2,
    "الثالث": 2,
    "third": 2,
    "4": 3,
    "الرابع": 3,
    "fourth": 3,
}


def extract_mentions(text: str) -> list[str]:
    """Return unique lowercase @handle mentions in appearance order."""
    seen: list[str] = []
    for match in MENTION_RE.finditer(text or ""):
        handle = match.group(1).lower()
        if handle not in seen:
            seen.append(handle)
    return seen


def friend_choice_label(friend: dict[str, Any]) -> str:
    """Human-friendly disambiguation label like `أحمد سمير (@ahmed_s)`."""
    name = str(friend.get("display_name") or "").strip()
    handle = str(friend.get("handle") or "").strip()
    if not handle:
        return name
    if name and policy.normalize(name) != handle.lower():
        return f"{name} (@{handle})"
    return f"@{handle}"


def _friend_id(friend: dict[str, Any]) -> str:
    return str(friend.get("friend_id") or friend.get("id") or "")


def _unique_or_candidates(
    hits: list[dict[str, Any]],
) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    if len(hits) == 1:
        return hits[0], []
    if len(hits) > 1:
        return None, hits[:4]
    return None, []


def _by_linked_people(
    norm: str,
    friends: Sequence[dict[str, Any]],
    people_rows: Sequence[dict[str, Any]],
) -> dict[str, Any] | None:
    if not norm:
        return None
    by_id = {_friend_id(f): f for f in friends if _friend_id(f)}
    for row in people_rows:
        fid = str(row.get("friend_user_id") or "")
        if fid in by_id and norm in (row.get("RowKey"), policy.normalize(row.get("name") or "")):
            return by_id[fid]
    return next((f for f in by_id.values() if f.get("people_key") == norm), None)


def _match_exact_handle(
    raw_handle: str, friends: Sequence[dict[str, Any]]
) -> dict[str, Any] | None:
    if not raw_handle:
        return None
    return next(
        (f for f in friends if str(f.get("handle") or "").lower() == raw_handle),
        None,
    )


def _name_hits(norm: str, friends: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    if not norm:
        return []
    exact = [f for f in friends if policy.normalize(f.get("display_name") or "") == norm]
    if exact or len(norm) < 2:
        return exact
    return [
        f
        for f in friends
        if norm in policy.normalize(f.get("display_name") or "").split()
        or policy.normalize(f.get("display_name") or "").startswith(f"{norm} ")
    ]


def _prefix_handle_hits(raw_handle: str, friends: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    if not raw_handle or len(raw_handle) < 3 or not _HANDLE_SHAPE.fullmatch(raw_handle):
        return []
    return [f for f in friends if str(f.get("handle") or "").lower().startswith(raw_handle)]


def match_friend(
    spoken: str,
    friends: Sequence[dict[str, Any]],
    people_rows: Sequence[dict[str, Any]] = (),
) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    """Match a spoken name or `@handle` against connected friends; return `(hit, candidates)`."""
    raw = str(spoken or "").strip()
    if not raw or not friends:
        return None, []
    raw_handle = raw.lstrip("@").lower()
    exact_handle = _match_exact_handle(raw_handle, friends)
    if exact_handle is not None:
        return exact_handle, []
    norm = policy.normalize(raw)
    linked = _by_linked_people(norm, friends, people_rows)
    if linked is not None:
        return linked, []
    hits = _name_hits(norm, friends) or _prefix_handle_hits(raw_handle, friends)
    return _unique_or_candidates(hits)


def _exact_choice(lowered: str, choices: Sequence[dict[str, Any]]) -> dict[str, Any] | None:
    handle_in = lowered.lstrip("@")
    for choice in choices:
        label = str(choice.get("label") or "").strip().lower()
        handle = str(choice.get("handle") or "").strip().lower()
        if lowered == label or (handle and handle_in == handle):
            return choice
    return None


def pick_friend_choice(text: str, choices: Sequence[dict[str, Any]]) -> dict[str, Any] | None:
    """Resolve a user disambiguation reply (ordinal, chip label, `@handle`, or full name)."""
    raw = str(text or "").strip()
    if len(choices) < 2 or not raw:
        return None
    idx = _ORDINAL_KEYS.get(policy.normalize(raw))
    if idx is not None and 0 <= idx < len(choices):
        return choices[idx]
    exact = _exact_choice(raw.lower(), choices)
    if exact is not None:
        return exact
    hit, cands = match_friend(raw, choices)
    return hit if hit and not cands else None
