"""Inbound brokerage email / SMS webhooks and gzipped static file serving."""

from __future__ import annotations

import hmac
import json
from datetime import datetime
from typing import Any

from falousi import proposals, trace, usage
from falousi.api.helpers import Response, _ApiHost, _empty, _json, _text
from falousi.api.request_scope import active_scope, last_uid
from falousi.api.static_files import accepts_gzip, serve_static
from falousi.domain import dates, messages, policy
from falousi.domain.money import fmt, to_pt


class StaticWebhookRoutesMixin(_ApiHost):
    """Serve inbound email/SMS webhooks and SPA static bundles with missing-asset 404 guards."""

    def _inbound(self, headers: dict[str, Any], body: bytes, now: datetime) -> Response:
        """Verify inbound secret & DKIM before reading brokerage email."""
        given = str(headers.get("x-inbound-secret", ""))
        if not self.inbound_secret or not hmac.compare_digest(
            given.encode(), self.inbound_secret.encode()
        ):
            trace.outsider("bad_secret")
            return _empty(200)
        data = self._body(body)
        from falousi import readers

        if not readers.sender_is_allowed(data.get("from")) or not readers.dkim_passed(
            data.get("authentication_results")
        ):
            return _empty(200)
        if not self.read_email:
            return _empty(503)
        reference = _text(data.get("id"), "id", 100, True)
        if not self.store.claim("email", reference):
            return _empty(200)
        result = self.read_email(
            _text(data.get("subject", ""), "subject", 300),
            _text(data.get("body", ""), "body", 100_000),
        )
        trades: list[dict[str, Any]] = [
            {
                "ticker": trade.ticker,
                "side": trade.side,
                "quantity": trade.quantity,
                "price_pt": to_pt(trade.price),
                "fees_pt": to_pt(trade.fees or 0),
                "date": trade.date or "",
            }
            for trade in result.trades
        ]
        balance = (
            to_pt(result.balance) if result.balance is not None and result.balance >= 0 else None
        )
        if result.confidence == "low":
            if trades or balance is not None or result.doc != "other":
                self._propose_review(trades, balance, reference, now)
            return _empty(200)
        for trade in trades:
            self.core.save_trade(
                trade, trade["date"] or dates.local_date(now), "email", reference, now
            )
            if self.notify:
                self.notify(
                    messages.EMAIL_TRADE.format(
                        side=messages.SIDES[trade["side"]],
                        quantity=f"{trade['quantity']:g}",
                        ticker=trade["ticker"],
                        price=fmt(trade["price_pt"]),
                    )
                )
        if balance is not None:
            self.core.save_valuation(
                self.core.default_investment_account(),
                "",
                balance,
                dates.local_date(now),
                "email",
                now,
            )
        return _empty(200)

    def _propose_review(
        self, trades: list[dict[str, Any]], balance: int | None, reference: str, now: datetime
    ) -> None:
        payload = {"trades": trades, "balance_pt": balance, "ref": reference}
        proposals.save(self.store, "email_review", payload, messages.EMAIL_REVIEW, "", now)

    @staticmethod
    def _extract_sms_payload(body: bytes | str | None) -> tuple[str, str, str]:
        raw_str = (
            body.decode("utf-8", errors="replace")
            if isinstance(body, (bytes, bytearray))
            else str(body or "")
        )
        sender, received_at, text = "", "", raw_str
        try:
            parsed = json.loads(raw_str)
            if isinstance(parsed, dict):
                text = str(parsed.get("text") or "")
                sender = str(parsed.get("sender") or "")[:80]
                received_at = str(parsed.get("received_at") or "")[:40]
        except ValueError:
            pass
        return text.strip()[:2000], sender, received_at

    def _resolve_sms_user(self, given: str) -> tuple[bool, dict[str, Any] | None]:
        if self.inbound_sms_secret and hmac.compare_digest(
            given.encode(), self.inbound_sms_secret.encode()
        ):
            return True, None
        user = self.users.by_sms_token(given) if (given and self.users) else None
        return (True, user) if user is not None else (False, None)

    def _process_sms(self, body: bytes, now: datetime) -> Response:
        text, sender, received_at = self._extract_sms_payload(body)
        if not text or not policy.looks_like_money_sms(text):
            trace.drop()
            return _json({"ok": True, "status": "ignored"})
        if not self.read_sms:
            return _empty(503)
        if usage.over_cap(self.store, now):
            return _json({"ok": False, "error": "ai_cap"}, 429)
        out = self.core.ingest_sms(
            text,
            sender=sender,
            received_at=received_at,
            read_sms=self.read_sms,
            notify=self.notify,
            now=now,
        )
        if out.get("status") == "ignored":
            trace.drop()
        return _json(out)

    def _inbound_sms(self, headers: dict[str, Any], body: bytes, now: datetime) -> Response:
        """iOS Shortcut / webhook SMS endpoint supporting owner env secret and per-user keys."""
        given = str(headers.get("x-sms-secret", ""))
        ok, user = self._resolve_sms_user(given)
        if not ok:
            trace.outsider("bad_secret")
            return _empty(200)
        if user is None:
            return self._process_sms(body, now)
        if user.get("role") != "super_admin":
            trace.redact()
        scope = self._build_scope(user)
        last_uid.set(user["id"])
        token = active_scope.set(scope)
        try:
            return self._process_sms(body, now)
        finally:
            active_scope.reset(token)

    @staticmethod
    def _accepts_gzip(headers: dict[str, Any] | None) -> bool:
        return accepts_gzip(headers)

    def _static(self, path: str, headers: dict[str, Any] | None = None) -> Response:
        return serve_static(path, headers, cache=self._static_cache)
