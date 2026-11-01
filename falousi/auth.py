"""Web login: one password, then a signed cookie (SPEC section 12). The password itself is never stored or logged."""

import base64
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta

COOKIE_DAYS = 30
COOKIE_NAME = "falousi_session"
MAX_FAILURES = 5
LOCK_MINUTES = 15
LOCK_ROW = "login-lock"
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2**15, 8, 1
SCRYPT_MEMORY = 64 * 1024 * 1024


def _scrypt(password, salt, n, r, p):
    return hashlib.scrypt(password.encode(), salt=salt, n=n, r=r, p=p, maxmem=SCRYPT_MEMORY)


def hash_password(password):
    salt = secrets.token_bytes(16)
    digest = _scrypt(password, salt, SCRYPT_N, SCRYPT_R, SCRYPT_P)
    encoded = [base64.b64encode(part).decode() for part in (salt, digest)]
    return "$".join(["scrypt", str(SCRYPT_N), str(SCRYPT_R), str(SCRYPT_P), *encoded])


def password_matches(password, stored):
    """False for anything malformed, including a setting that has no password yet."""
    try:
        name, n, r, p, salt, digest = stored.split("$")
        if name != "scrypt" or not password:
            return False
        expected = base64.b64decode(digest)
        return hmac.compare_digest(_scrypt(password, base64.b64decode(salt), int(n), int(r), int(p)), expected)
    except (AttributeError, ValueError):
        return False


def is_locked(store, now):
    row = store.get("state", LOCK_ROW)
    return bool(row and row.get("locked_until")) and datetime.fromisoformat(row["locked_until"]) > now


def record_failure(store, now):
    """Too many wrong passwords lock login for everyone, because the site is public and there is one user."""
    row = store.get("state", LOCK_ROW) or {}
    expired = row.get("locked_until") and datetime.fromisoformat(row["locked_until"]) <= now
    failures = 1 if expired else row.get("failures", 0) + 1
    locked_until = (now + timedelta(minutes=LOCK_MINUTES)).isoformat() if failures >= MAX_FAILURES else ""
    store.merge("state", LOCK_ROW, {"failures": failures, "locked_until": locked_until})


def clear_failures(store):
    if store.get("state", LOCK_ROW):
        store.delete("state", LOCK_ROW)


def _signature(secret, expires):
    return hmac.new(secret.encode(), str(expires).encode(), hashlib.sha256).hexdigest()


def session_cookie(secret, now):
    expires = int((now + timedelta(days=COOKIE_DAYS)).timestamp())
    value = f"{expires}.{_signature(secret, expires)}"
    return f"{COOKIE_NAME}={value}; Max-Age={COOKIE_DAYS * 86400}; Path=/; HttpOnly; Secure; SameSite=Strict"


def session_is_valid(secret, cookie_header, now):
    """Rotating the secret logs out everywhere."""
    if not secret:
        return False
    for part in (cookie_header or "").split(";"):
        name, _, value = part.strip().partition("=")
        if name == COOKIE_NAME:
            expires, _, signature = value.partition(".")
            if expires.isdigit() and hmac.compare_digest(signature, _signature(secret, int(expires))):
                return int(expires) > now.timestamp()
    return False
