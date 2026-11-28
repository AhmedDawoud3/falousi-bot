"""Home, capture (message/voice/screenshot), translate, inbound webhooks, login, static."""

from __future__ import annotations

import gzip
import hmac
import json
import mimetypes
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

from falousi import planner, proposals, trace, usage
from falousi.api import auth
from falousi.api.helpers import (
    CLAIM_TTL_MINUTES,
    GZIP_EXTS,
    LOGIN_FORM,
    LOGIN_LOCKED,
    LOGIN_PAGE,
    LOGIN_WRONG,
    MAX_AUDIO_BYTES,
    RECENT_ENTRIES,
    SECURITY_HEADERS,
    Response,
    _ApiHost,
    _empty,
    _entry_sort_key,
    _json,
    _text,
    _undo,
    dist_dir,
    entry_view,
)
from falousi.domain import dates, messages, policy
from falousi.domain.money import fmt, to_pt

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


class HomeRoutesMixin(_ApiHost):
    """Home dashboard, text/voice/screenshot capture, login, webhooks, and static assets."""

    def _origin_ok(self, headers: dict[str, Any]) -> bool:
        return str(headers.get("origin", "")).rstrip("/") == self.base_url

    @staticmethod
    def _secured(response: Response) -> Response:
        response.headers = SECURITY_HEADERS | response.headers
        return response

    @staticmethod
    def _login_page(message: str = "", status: int = 200) -> Response:
        html = LOGIN_PAGE.format(message=message, form=LOGIN_FORM)
        return Response(status, html.encode(), content_type="text/html; charset=utf-8")

    def _login(
        self,
        method: str,
        query: dict[str, Any],
        headers: dict[str, Any],
        body: bytes,
        now: datetime,
    ) -> Response:
        if method == "GET":
            return self._login_page()
        if method != "POST" or not self._origin_ok(headers):
            return _empty(403)
        if auth.is_locked(self.store, now):
            return self._login_page(LOGIN_LOCKED, 429)
        password = (parse_qs(body.decode(errors="replace")).get("password") or [""])[0]
        if not auth.password_matches(password, self.password_hash):
            auth.record_failure(self.store, now)
            locked = auth.is_locked(self.store, now)
            return self._login_page(LOGIN_LOCKED if locked else LOGIN_WRONG, 429 if locked else 401)
        auth.clear_failures(self.store)
        return Response(
            303, headers={"Location": "/", "Set-Cookie": auth.session_cookie(self.secret, now)}
        )

    def home(self, *, query: dict[str, Any] | None = None, now: datetime, **_: Any) -> Response:
        rows_live = self.store.rows("transactions", "deleted eq false")
        month = self.core.free(now, live_rows=rows_live)
        rows = sorted(rows_live, key=_entry_sort_key, reverse=True)[:RECENT_ENTRIES]
        names = self._names()
        pending = self.core.pending_question(now)
        unsplit = self.core.unsplit_income(now, live_rows=rows_live)
        today = now.astimezone(dates.TZ).date()
        config = self.core._config(create=False)
        pace_start = (query or {}).get("pace_start") or config.get("pace_start", "")
        on_track = planner.spending_pace(
            month.free_rows,
            month.budget_pt,
            month.key,
            today,
            pool_start=month.start,
            pace_start=pace_start,
        )
        if month.start:
            pool_state = "empty" if (month.budget_pt == 0 and month.split_count == 0) else "active"
            formula = planner.pool_formula_inputs(
                mode="income",
                pool_opening_pt=month.opening_pt,
                split_in_pt=month.split_in_pt,
                spent_pt=month.used_pt,
                budget_pt=month.budget_pt,
                remaining_pt=month.remaining_pt,
                days_in_period=on_track["days_in_period"],
            )
        else:
            pool_state = ""
            formula = planner.pool_formula_inputs(
                mode="monthly",
                pool_opening_pt=0,
                split_in_pt=month.budget_pt,
                spent_pt=month.used_pt,
                budget_pt=month.budget_pt,
                remaining_pt=month.remaining_pt,
                days_in_period=on_track["days_in_period"],
            )
        active_goals = self.store.rows("goals", "status eq 'active'")
        if active_goals:
            plans = self.store.rows("plans")
            splits = self.core.splits(live_rows=rows_live)
            goals = sorted(
                (planner.goal_view(goal, plans, month.key, splits) for goal in active_goals),
                key=lambda goal: goal["priority"],
            )[:4]
        else:
            goals = []
        valuations = self.store.rows("valuations")
        trades = [row for row in self.store.rows("trades") if not row.get("deleted")]
        account_views = self._account_views(rows=rows_live, valuations=valuations, trades=trades)
        money = planner.money_now(self.core.read_accounts(), rows_live, valuations, trades)
        liquid_pt = sum(
            acc["balance_pt"]
            for acc in account_views
            if not acc.get("archived") and acc.get("liquid")
        )
        valued_inv = [
            acc
            for acc in account_views
            if not acc.get("archived") and not acc.get("liquid") and acc["has_valuation"]
        ]
        investments_pt = sum(acc["value_pt"] for acc in valued_inv) if valued_inv else None
        investments_at_cost = bool(valued_inv) and any(acc.get("at_cost") for acc in valued_inv)
        snap = self.store.get("state", "bank_snapshot")
        bank_snapshot = None
        if snap and snap.get("balance_pt") is not None:
            cash_accs = [
                acc
                for acc in account_views
                if not acc.get("archived") and acc.get("type") == "cash"
            ]
            bank_accs = [
                acc
                for acc in account_views
                if not acc.get("archived") and acc.get("type") == "bank"
            ]
            if bank_accs and cash_accs:
                est_cash_pt = sum(acc["balance_pt"] for acc in cash_accs)
            else:
                est_cash_pt = max(0, liquid_pt - int(snap["balance_pt"]))
            bank_snapshot = {
                "balance_pt": int(snap["balance_pt"]),
                "card_last4": snap.get("card_last4", ""),
                "date": snap.get("date", ""),
                "time": snap.get("time", ""),
                "estimated_cash_pt": est_cash_pt,
            }
        return _json(
            {
                "mode": "income" if month.start else "monthly",
                "pool_start": month.start,
                "pace_start": config.get("pace_start", ""),
                "pool_state": pool_state,
                "pool_opening_pt": month.opening_pt,
                "split_in_pt": month.split_in_pt,
                "formula": formula,
                "unsplit_pt": sum(row["amount_pt"] for row in unsplit),
                "unsplit_count": len(unsplit),
                "month": month.key,
                "budget_pt": month.budget_pt,
                "used_pt": month.used_pt,
                "remaining_pt": month.remaining_pt,
                "count": len(month.free_rows),
                "guidance": (
                    self.core.runway(month, now, live_rows=rows_live)
                    if month.start
                    else planner.guidance(month.used_pt, month.budget_pt, now)
                ),
                "on_track": on_track,
                "goals": goals,
                "pending": pending,
                "pending_choices": self.core.pending_choices(now),
                "pending_type": (self.core.pending_question_meta(now) or {}).get("type", ""),
                "recent": [entry_view(row, names) for row in rows],
                "accounts": account_views,
                "liquid_pt": liquid_pt,
                "investments_pt": investments_pt,
                "investments_at_cost": investments_at_cost,
                "net_worth_pt": money["total_pt"],
                "categories": sorted(row["canonical"] for row in self.store.rows("categories")),
                "merchants": sorted(
                    {row["name"] for row in self.store.rows("merchants") if row.get("name")}
                ),
                "people": [{"key": key, "name": name} for key, name in names.items()],
                "reads_screenshots": bool(self.read_screenshot),
                "bank_snapshot": bank_snapshot,
                "insight": (self.store.get("state", "insight") or {}).get("text", "")
                if self.agent
                else "",
                "empty": False if rows_live else self.core.is_empty_for_restore(),
            }
        )

    def _claimed_reply(self, message_id: str, now: datetime) -> dict[str, Any]:
        row = self.store.get("state", f"msg-web-{message_id}") or {}
        raw = row.get("payload") or ""
        expires = row.get("expires_at") or ""
        if not raw or not expires:
            return {"reply": ""}
        try:
            if datetime.fromisoformat(expires) <= now:
                return {"reply": ""}
            loaded = json.loads(raw)
            return loaded if isinstance(loaded, dict) else {"reply": ""}
        except (TypeError, ValueError):
            return {"reply": ""}

    def _remember_claim(
        self, message_id: str, payload: dict[str, Any], now: datetime
    ) -> dict[str, Any]:
        raw = json.dumps(payload, ensure_ascii=False)
        if len(raw.encode("utf-8")) > 48_000:
            minimal = {
                k: payload[k]
                for k in ("reply", "undo", "question", "choices", "heard")
                if k in payload
            }
            raw = json.dumps(minimal, ensure_ascii=False)
        self.store.merge(
            "state",
            f"msg-web-{message_id}",
            {
                "payload": raw,
                "expires_at": (now + timedelta(minutes=CLAIM_TTL_MINUTES)).isoformat(),
            },
        )
        return payload

    def message(self, *, body: bytes, now: datetime, **_: Any) -> Response:
        data = self._body(body)
        message_id = _text(data.get("id"), "id", 64, True)
        text = _text(data.get("text"), "text", 500, True)
        if not self.store.claim("web", message_id):
            return _json(self._claimed_reply(message_id, now))
        turn: dict[str, Any] = {}
        with self.core.collecting_saved() as saved:
            if text.startswith("/"):
                reply = self.core.command(text, now).text
            else:
                reply = self.core.handle_text(
                    text, "text", "web", message_id, now, self._on_ask(now, turn)
                )
        meta = (self._audit_saved(saved, now) if saved else {}) | _undo(turn)
        meta |= self._question_meta(reply, saved, meta, now, text=text)
        payload = {"reply": self._localize_reply(reply, data.get("lang"))} | meta
        return _json(self._remember_claim(message_id, payload, now))

    def _question_meta(
        self,
        reply: str,
        saved: list[dict[str, Any]],
        meta: dict[str, Any],
        now: datetime,
        text: str = "",
    ) -> dict[str, Any]:
        if saved or meta:
            return {}
        info = self.core.pending_question_meta(now, reply=reply, text=text)
        if not info:
            return {}
        out: dict[str, Any] = {"question": info}
        if info.get("choices"):
            out["choices"] = info["choices"]
        return out

    def _localize_reply(self, reply: str, lang: Any) -> str:
        if not reply or lang not in ("en", "ar"):
            return reply
        mapped = self._translate_batch([reply], lang)
        return mapped.get(reply.strip(), reply)

    def _translate_batch(self, texts: list[str], target_lang: str) -> dict[str, str]:
        if self.translate:
            return self.translate(texts, target_lang)
        from falousi import translate as tr_mod

        return tr_mod.translate_texts(None, "", texts, target_lang, store=self.store)

    def translate_view(self, *, body: bytes, **_: Any) -> Response:
        from falousi.api.helpers import Invalid

        data = self._body(body)
        target = data.get("target", "en")
        if target not in ("en", "ar"):
            raise Invalid("target")
        raw_texts = data.get("texts")
        if not isinstance(raw_texts, list):
            raise Invalid("texts")
        from falousi import translate as tr_mod

        cleaned = [
            str(item)[: tr_mod.MAX_TEXT_LEN]
            for item in raw_texts[: tr_mod.MAX_BATCH]
            if isinstance(item, str) and item.strip()
        ]
        return _json({"translations": self._translate_batch(cleaned, target)})

    def _on_ask(self, now: datetime, turn: dict[str, Any]) -> Any:
        if not self.agent:
            return None

        def ask(question: str) -> str:
            turn.update(self.agent.chat_turn(question, now, source="web"))
            return turn["text"]

        return ask

    def screenshot(
        self, *, headers: dict[str, Any], body: bytes, now: datetime, **_: Any
    ) -> Response:
        """Keep image bytes in memory only for the duration of the call."""
        from falousi.api.helpers import Invalid

        if not self.read_screenshot:
            return _empty(404)
        message_id = _text(headers.get("x-message-id"), "id", 64, True)
        if not body or len(body) > MAX_AUDIO_BYTES:
            raise Invalid("image")
        if not self.store.claim("web", message_id):
            return _json(self._claimed_reply(message_id, now))
        raw_type = (headers.get("content-type") or "image/jpeg").split(";", 1)[0].strip().lower()
        media_type = (
            "image/jpeg"
            if raw_type in ("", "image/jpg") or not raw_type.startswith("image/")
            else raw_type
        )
        result = self.read_screenshot(body, media_type)
        with self.core.collecting_saved() as saved:
            reply = self.core.handle_screenshot(result, "web", message_id, now)
        meta = self._audit_saved(saved, now) if saved else {}
        meta |= self._question_meta(reply, saved, meta, now)
        payload = {"reply": reply} | meta
        return _json(self._remember_claim(message_id, payload, now))

    def voice(self, *, headers: dict[str, Any], body: bytes, now: datetime, **_: Any) -> Response:
        from falousi.api.helpers import Invalid

        message_id = _text(headers.get("x-message-id"), "id", 64, True)
        if len(body) > MAX_AUDIO_BYTES:
            raise Invalid("audio")
        if not self.store.claim("web", message_id):
            return _json(self._claimed_reply(message_id, now))
        seconds = int(float(headers.get("x-seconds") or 0))
        refusal = self.core.voice_refusal(seconds, now)
        if refusal:
            return _json(self._remember_claim(message_id, {"reply": refusal}, now))
        heard = self.listen(body, headers.get("content-type", "audio/webm")).strip()
        if not heard:
            return _json(self._remember_claim(message_id, {"reply": self.core.failure_text()}, now))
        turn: dict[str, Any] = {}
        with self.core.collecting_saved() as saved:
            reply = self.core.handle_text(
                heard, "voice", "web", message_id, now, self._on_ask(now, turn)
            )
        meta = (self._audit_saved(saved, now) if saved else {}) | _undo(turn)
        meta |= self._question_meta(reply, saved, meta, now, text=heard)
        payload = {
            "reply": self._localize_reply(reply, headers.get("x-lang")),
            "heard": heard,
        } | meta
        return _json(self._remember_claim(message_id, payload, now))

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

    def _inbound_sms(self, headers: dict[str, Any], body: bytes, now: datetime) -> Response:
        """iOS Shortcut / webhook SMS endpoint."""
        given = str(headers.get("x-sms-secret", ""))
        if not self.inbound_sms_secret or not hmac.compare_digest(
            given.encode(), self.inbound_sms_secret.encode()
        ):
            trace.outsider("bad_secret")
            return _empty(200)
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

    @staticmethod
    def _accepts_gzip(headers: dict[str, Any] | None) -> bool:
        for key, value in (headers or {}).items():
            if key.lower() != "accept-encoding":
                continue
            for token in str(value).split(","):
                name, _, params = token.strip().partition(";")
                if name.strip().lower() == "gzip" and "q=0" not in params.replace(" ", "").lower():
                    return True
        return False

    def _static(self, path: str, headers: dict[str, Any] | None = None) -> Response:
        dist = dist_dir()
        relative = path.lstrip("/") or "index.html"
        target = (dist / relative).resolve()
        if not target.is_relative_to(dist.resolve()):
            target = dist / "index.html"
            if not target.is_file():
                return _empty(404)
        elif not target.is_file():
            if relative.startswith("assets/") or Path(relative).suffix.lower() in _ASSET_EXTS:
                return _empty(404)
            target = dist / "index.html"
            if not target.is_file():
                return _empty(404)
        content_type = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        if target.suffix == ".webmanifest":
            content_type = "application/manifest+json"
        cache = (
            "public, max-age=31536000, immutable" if "/assets/" in target.as_posix() else "no-cache"
        )
        stat = target.stat()
        stamp = (target, stat.st_mtime_ns, stat.st_size)
        cached = self._static_cache.get(stamp)
        if cached is None:
            raw_bytes = target.read_bytes()
            gz_bytes = (
                gzip.compress(raw_bytes, compresslevel=6)
                if target.suffix.lower() in GZIP_EXTS
                else None
            )
            cached = (raw_bytes, gz_bytes)
            if len(self._static_cache) >= 128:
                self._static_cache.clear()
            self._static_cache[stamp] = cached
        raw_bytes, gz_bytes = cached
        resp_headers = {"Cache-Control": cache}
        if gz_bytes is not None:
            resp_headers["Vary"] = "Accept-Encoding"
            if self._accepts_gzip(headers):
                resp_headers["Content-Encoding"] = "gzip"
                return Response(body=gz_bytes, content_type=content_type, headers=resp_headers)
        return Response(body=raw_bytes, content_type=content_type, headers=resp_headers)
