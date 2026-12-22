"""Lightweight TTL cache helpers shared by Table Storage wrappers."""

from __future__ import annotations

import threading
import time
from typing import Any

DIRECTORY_CACHE_SECONDS = 60.0
CACHEABLE_FILTERS = frozenset({"", "deleted eq false", "status eq 'active'", "status eq 'open'"})
EPHEMERAL_STATE_PREFIXES = ("ai-usage-", "msg-")


def cache_get[T](
    cache: dict[Any, tuple[float, T]],
    key: Any,
    ttl: float,
    lock: threading.Lock | None = None,
) -> tuple[bool, T | None]:
    """Look up `key` in a monotonic-timestamped TTL dict; returns `(hit, value)`."""
    if ttl <= 0:
        return False, None
    now = time.monotonic()
    if lock is not None:
        with lock:
            entry = cache.get(key)
    else:
        entry = cache.get(key)
    if entry is None or now - entry[0] >= ttl:
        return False, None
    return True, entry[1]


def cache_set[T](
    cache: dict[Any, tuple[float, T]],
    key: Any,
    value: T,
    lock: threading.Lock | None = None,
) -> None:
    """Store `value` in a monotonic-timestamped TTL dict."""
    entry = (time.monotonic(), value)
    if lock is not None:
        with lock:
            cache[key] = entry
    else:
        cache[key] = entry


def cache_pop(
    cache: dict[Any, tuple[float, Any]],
    *keys: Any,
    lock: threading.Lock | None = None,
) -> None:
    """Remove one or more keys from `cache` if present."""
    if lock is not None:
        with lock:
            for key in keys:
                cache.pop(key, None)
    else:
        for key in keys:
            cache.pop(key, None)


def cache_evict_table(
    cache: dict[tuple[str, str], tuple[float, Any]],
    table: str | None,
    lock: threading.Lock | None = None,
) -> None:
    """Drop cached entries for `table` (or all entries when `table` is None)."""

    def _drop() -> None:
        if table is None:
            cache.clear()
            return
        for key in [k for k in cache if k[0] == table]:
            del cache[key]

    if lock is not None:
        with lock:
            _drop()
    else:
        _drop()
