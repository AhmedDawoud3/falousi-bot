"""Web login: a one-time link from the bot, then a signed cookie (SPEC section 12)."""

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta

LINK_MINUTES = 5
COOKIE_DAYS = 30
COOKIE_NAME = "falousi_session"


def _row(token):
    return f"login-{hashlib.sha256(token.encode()).hexdigest()}"


def create_login_token(store, now):
    token = secrets.token_urlsafe(32)
    expires = (now + timedelta(minutes=LINK_MINUTES)).isoformat()
    store.merge("state", _row(token), {"expires_at": expires})
    return token


def token_is_valid(store, token, now):
    """Looking never consumes it, because Telegram and scanners fetch links for previews."""
    row = store.get("state", _row(token)) if token else None
    return bool(row) and datetime.fromisoformat(row["expires_at"]) > now


def consume_login_token(store, token, now):
    if not token_is_valid(store, token, now):
        return False
    store.delete("state", _row(token))
    return True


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
