"""Web capture endpoints (message, voice, screenshot), claims cache, and translation."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any

from falousi.api.helpers import (
    CLAIM_TTL_MINUTES,
    MAX_AUDIO_BYTES,
    Invalid,
    Response,
    _ApiHost,
    _empty,
    _json,
    _text,
    _undo,
)


class CaptureRoutesMixin(_ApiHost):
    """Handle web text, voice, screenshot capture, idempotent claims, and translations."""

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
