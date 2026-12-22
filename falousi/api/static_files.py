"""Pure stdlib static asset serving with gzip compression, strong ETags, and zero heavy imports."""

from __future__ import annotations

import gzip
import hashlib
import mimetypes
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

_DEFAULT_DIST = Path(__file__).resolve().parent.parent.parent / "web" / "dist"
_DEFAULT_ROOT = os.path.normpath(str(_DEFAULT_DIST.resolve()))
_DEFAULT_INDEX = os.path.normpath(os.path.join(_DEFAULT_ROOT, "index.html"))

GZIP_EXTS = frozenset(
    {".html", ".js", ".mjs", ".css", ".svg", ".json", ".webmanifest", ".txt", ".map"}
)
_ASSET_EXTS = frozenset(
    {
        ".js",
        ".mjs",
        ".css",
        ".map",
        ".json",
        ".webmanifest",
        ".woff2",
        ".woff",
        ".ttf",
        ".svg",
        ".png",
        ".jpg",
        ".jpeg",
        ".webp",
        ".ico",
    }
)
_CLERK_ORIGINS = "https://*.clerk.accounts.dev https://*.clerk.com https://*.protect.clerk.com"
_TURNSTILE = "https://challenges.cloudflare.com"
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        f"default-src 'self'; script-src 'self' {_CLERK_ORIGINS} {_TURNSTILE}; "
        f"worker-src 'self' blob:; style-src 'self' 'unsafe-inline' {_CLERK_ORIGINS}; "
        f"connect-src 'self' {_CLERK_ORIGINS} {_TURNSTILE}; "
        f"img-src 'self' data: blob: https://img.clerk.com https://*.clerk.com; "
        f"font-src 'self' https://*.clerk.com; "
        f"frame-src 'self' {_TURNSTILE} {_CLERK_ORIGINS}; "
        "frame-ancestors 'none'; base-uri 'none'"
    ),
    # Not no-referrer: that sends "Origin: null" on form posts, which fails origin check.
    "Referrer-Policy": "same-origin",
    "X-Content-Type-Options": "nosniff",
}

_MAX_CACHE_ENTRIES = 128
_CachedAsset = tuple[bytes, bytes | None, str, str, str]
_DEFAULT_CACHE: dict[Any, _CachedAsset] = {}


@dataclass
class Response:
    """Minimal HTTP response container shared between static fast-path and WebApi."""

    status: int = 200
    body: bytes = b""
    headers: dict[str, str] = field(default_factory=dict)
    content_type: str = ""


def _empty(status: int) -> Response:
    return Response(status)


def dist_dir() -> Path:
    """Resolve static build directory dynamically so tests can patch falousi.api.DIST."""
    mod = sys.modules.get("falousi.api")
    val = getattr(mod, "DIST", None) if mod is not None else None
    return val if isinstance(val, Path) else _DEFAULT_DIST


def is_static_path(clean_path: str) -> bool:
    """Return True when a stripped request path should be served as a static asset or SPA route."""
    return clean_path != "login" and not clean_path.startswith("api/")


def accepts_gzip(headers: dict[str, Any] | None) -> bool:
    """Return True when request headers advertise gzip without q=0."""
    for key, value in (headers or {}).items():
        if key.lower() != "accept-encoding":
            continue
        for token in str(value).split(","):
            name, _, params = token.strip().partition(";")
            if name.strip().lower() == "gzip" and "q=0" not in params.replace(" ", "").lower():
                return True
    return False


def _etag_matches(headers: dict[str, Any] | None, etag: str) -> bool:
    if not headers:
        return False
    raw = next((str(v) for k, v in headers.items() if k.lower() == "if-none-match"), "")
    if not raw:
        return False
    target = etag.removeprefix("W/").strip()
    for part in raw.split(","):
        candidate = part.strip()
        if candidate == "*" or candidate.removeprefix("W/").strip() == target:
            return True
    return False


def _is_missing_asset(relative: str) -> bool:
    return relative.replace("\\", "/").startswith("assets/") or (
        Path(relative).suffix.lower() in _ASSET_EXTS
    )


def _store_entry(cache: dict[Any, Any], key: Any, entry: _CachedAsset) -> None:
    if len(cache) >= _MAX_CACHE_ENTRIES:
        cache.clear()
    cache[key] = entry


def _build_asset_entry(target: Path) -> _CachedAsset:
    raw_bytes = target.read_bytes()
    gz_bytes = (
        gzip.compress(raw_bytes, compresslevel=6) if target.suffix.lower() in GZIP_EXTS else None
    )
    etag = f'"{hashlib.sha256(raw_bytes).hexdigest()[:16]}"'
    content_type = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
    if target.suffix == ".webmanifest":
        content_type = "application/manifest+json"
    cache_control = (
        "public, max-age=31536000, immutable" if "/assets/" in target.as_posix() else "no-cache"
    )
    return (raw_bytes, gz_bytes, etag, content_type, cache_control)


def _resolve_default_entry(relative: str, cache: dict[Any, Any]) -> _CachedAsset | None:
    norm = os.path.normpath(os.path.join(_DEFAULT_ROOT, relative))
    if not norm.startswith(_DEFAULT_ROOT + os.sep):
        norm = _DEFAULT_INDEX
    entry = cache.get(norm)
    if entry is not None:
        return entry
    target = Path(norm)
    if not target.is_file():
        if _is_missing_asset(relative):
            return None
        entry = cache.get(_DEFAULT_INDEX)
        if entry is None:
            index_path = Path(_DEFAULT_INDEX)
            if not index_path.is_file():
                return None
            entry = _build_asset_entry(index_path)
            _store_entry(cache, _DEFAULT_INDEX, entry)
        _store_entry(cache, norm, entry)
        return entry
    entry = _build_asset_entry(target)
    _store_entry(cache, norm, entry)
    return entry


def _resolve_custom_entry(dist: Path, relative: str, cache: dict[Any, Any]) -> _CachedAsset | None:
    dist_resolved = dist.resolve()
    target = (dist / relative).resolve()
    if not target.is_relative_to(dist_resolved):
        target = dist / "index.html"
    elif not target.is_file():
        if _is_missing_asset(relative):
            return None
        target = dist / "index.html"
    if not target.is_file():
        return None
    stat = target.stat()
    stamp = (target, stat.st_mtime_ns, stat.st_size)
    entry = cache.get(stamp)
    if entry is None:
        entry = _build_asset_entry(target)
        _store_entry(cache, stamp, entry)
    return entry


def serve_static(
    path: str,
    headers: dict[str, Any] | None = None,
    cache: dict[Any, Any] | None = None,
) -> Response:
    """Serve a static asset or SPA fallback with strong ETag, 304 handling, and gzip."""
    dist = dist_dir()
    relative = path.lstrip("/\\") or "index.html"
    store_cache = _DEFAULT_CACHE if cache is None else cache
    entry = (
        _resolve_default_entry(relative, store_cache)
        if dist == _DEFAULT_DIST
        else _resolve_custom_entry(dist, relative, store_cache)
    )
    if entry is None:
        return _empty(404)
    raw_bytes, gz_bytes, etag, content_type, cache_control = entry
    resp_headers: dict[str, str] = {"Cache-Control": cache_control, "ETag": etag}
    if gz_bytes is not None:
        resp_headers["Vary"] = "Accept-Encoding"
    if _etag_matches(headers, etag):
        return Response(304, b"", headers=SECURITY_HEADERS | resp_headers)
    if gz_bytes is not None and accepts_gzip(headers):
        resp_headers["Content-Encoding"] = "gzip"
        return Response(body=gz_bytes, content_type=content_type, headers=resp_headers)
    return Response(body=raw_bytes, content_type=content_type, headers=resp_headers)
