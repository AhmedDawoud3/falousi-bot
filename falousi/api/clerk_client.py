"""Minimal Clerk Backend REST API client over shared `httpx.Client`."""

from __future__ import annotations

from typing import Any

CLERK_API_BASE = "https://api.clerk.com/v1"


class ClerkApiError(RuntimeError):
    """Raised when Clerk's Backend API rejects an invitation or user lookup."""

    def __init__(self, status_code: int) -> None:
        super().__init__(f"clerk_http_{status_code}")
        self.status_code = status_code


def _is_verified_email(entry: Any) -> bool:
    return isinstance(entry, dict) and (entry.get("verification") or {}).get("status") == "verified"


def _pick_verified_email(addresses: list[Any], primary_id: Any) -> str:
    verified = [entry for entry in addresses if _is_verified_email(entry)]
    for entry in verified:
        if primary_id and entry.get("id") == primary_id:
            return str(entry.get("email_address") or "").strip().lower()
    return str(verified[0].get("email_address") or "").strip().lower() if verified else ""


class ClerkClient:
    """Manage Clerk invitations and look up verified primary emails without SDK bloat."""

    def __init__(self, http: Any, secret_key: str, redirect_url: str = "") -> None:
        self.http = http
        self.secret_key = str(secret_key or "").strip()
        self.redirect_url = str(redirect_url or "").strip()

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.secret_key}",
            "Content-Type": "application/json",
        }

    def create_invitation(self, email: str) -> dict[str, Any]:
        """Send an invitation email through Clerk and return the created invitation payload."""
        payload: dict[str, Any] = {
            "email_address": email.strip().lower(),
            "ignore_existing": True,
        }
        if self.redirect_url:
            payload["redirect_url"] = self.redirect_url
        resp = self.http.post(
            f"{CLERK_API_BASE}/invitations",
            headers=self._headers(),
            json=payload,
            timeout=15.0,
        )
        if resp.status_code >= 400:
            raise ClerkApiError(resp.status_code)
        data = resp.json()
        return data if isinstance(data, dict) else {}

    def revoke_invitation(self, invitation_id: str) -> None:
        """Revoke a pending Clerk invitation; ignores 404/400 if already redeemed."""
        if not invitation_id:
            return
        resp = self.http.post(
            f"{CLERK_API_BASE}/invitations/{invitation_id}/revoke",
            headers=self._headers(),
            timeout=15.0,
        )
        if resp.status_code >= 400 and resp.status_code not in (400, 404):
            raise ClerkApiError(resp.status_code)

    def get_user_email(self, clerk_id: str) -> str:
        """Look up a Clerk user's primary verified email on first login when omitted from JWT."""
        if not clerk_id or not self.secret_key:
            return ""
        resp = self.http.get(
            f"{CLERK_API_BASE}/users/{clerk_id}",
            headers=self._headers(),
            timeout=10.0,
        )
        if resp.status_code >= 400:
            return ""
        data = resp.json()
        if not isinstance(data, dict):
            return ""
        return _pick_verified_email(
            data.get("email_addresses") or [],
            data.get("primary_email_address_id"),
        )
