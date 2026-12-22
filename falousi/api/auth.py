"""Web authentication: Clerk RS256 JWT verification plus internal HMAC session cookies."""

from __future__ import annotations

import hashlib
import hmac
import textwrap
from datetime import datetime, timedelta
from functools import lru_cache
from typing import Any

import jwt
from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives import serialization

COOKIE_DAYS = 30
COOKIE_NAME = "falousi_session"
CLERK_COOKIE_NAME = "__session"


def normalize_pem_key(raw_key: str) -> str:
    """Normalize a PEM or raw base64 RSA public key string."""
    cleaned = str(raw_key or "").strip().replace("\\n", "\n")
    if not cleaned:
        return ""
    if "-----BEGIN" in cleaned:
        return cleaned
    wrapped = "\n".join(textwrap.wrap("".join(cleaned.split()), 64))
    return f"-----BEGIN PUBLIC KEY-----\n{wrapped}\n-----END PUBLIC KEY-----"


@lru_cache(maxsize=8)
def _cached_rsa_key(raw_key: str) -> Any:
    """Normalize and parse an RSA PEM public key once per key string."""
    pem = normalize_pem_key(raw_key)
    if not pem:
        return None
    try:
        return serialization.load_pem_public_key(pem.encode("ascii"))
    except (ValueError, TypeError, UnsupportedAlgorithm):
        return None


def extract_clerk_token(headers: dict[str, Any]) -> str:
    """Read Bearer token from `Authorization` header or fallback `__session` cookie."""
    auth_header = str(headers.get("authorization") or headers.get("Authorization") or "").strip()
    if auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip()
    cookie_header = str(headers.get("cookie") or headers.get("Cookie") or "")
    for part in cookie_header.split(";"):
        name, _, value = part.strip().partition("=")
        if name == CLERK_COOKIE_NAME and value:
            return value.strip()
    return ""


def _claim_email(payload: dict[str, Any]) -> str:
    for key in ("email", "email_address", "primary_email_address"):
        val = payload.get(key)
        if isinstance(val, str) and "@" in val:
            return val.strip().lower()
    return ""


def _claims_valid_for_request(payload: dict[str, Any], now: datetime, expected_azp: str) -> bool:
    now_ts = now.timestamp()
    exp = payload.get("exp")
    nbf = payload.get("nbf")
    if not isinstance(exp, int | float) or exp <= now_ts:
        return False
    if isinstance(nbf, int | float) and nbf > now_ts + 30:
        return False
    azp = str(payload.get("azp") or "").rstrip("/")
    return not (expected_azp and azp and azp != expected_azp.rstrip("/"))


def verify_clerk_jwt(
    token: str,
    public_key: str,
    now: datetime,
    *,
    expected_azp: str = "",
) -> dict[str, str] | None:
    """Statelessly verify a Clerk RS256 JWT against `public_key` at `now`."""
    key = _cached_rsa_key(public_key)
    if not token or key is None:
        return None
    try:
        payload = jwt.decode(
            token,
            key,
            algorithms=["RS256"],
            options={
                "verify_aud": False,
                "verify_exp": False,
                "verify_nbf": False,
                "require": ["sub", "exp"],
            },
        )
    except (jwt.PyJWTError, ValueError, TypeError):
        return None
    if not _claims_valid_for_request(payload, now, expected_azp):
        return None
    sub = str(payload.get("sub") or "").strip()
    return {"clerk_id": sub, "email": _claim_email(payload)} if sub else None


def _signature(secret: str, expires: int) -> str:
    return hmac.new(secret.encode(), str(expires).encode(), hashlib.sha256).hexdigest()


def session_cookie(secret: str, now: datetime) -> str:
    """Mint a signed HttpOnly SameSite=Strict internal owner session cookie (smoke/tests)."""
    expires = int((now + timedelta(days=COOKIE_DAYS)).timestamp())
    value = f"{expires}.{_signature(secret, expires)}"
    return (
        f"{COOKIE_NAME}={value}; Max-Age={COOKIE_DAYS * 86400}; "
        "Path=/; HttpOnly; Secure; SameSite=Strict"
    )


def session_is_valid(secret: str, cookie_header: str | None, now: datetime) -> bool:
    """Verify internal owner session cookie HMAC and expiration timestamp."""
    if not secret:
        return False
    for part in (cookie_header or "").split(";"):
        name, _, value = part.strip().partition("=")
        if name == COOKIE_NAME:
            expires, _, signature = value.partition(".")
            if expires.isdigit() and hmac.compare_digest(
                signature, _signature(secret, int(expires))
            ):
                return int(expires) > now.timestamp()
    return False
