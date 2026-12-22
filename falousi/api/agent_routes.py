"""Fallback inbox/proposal routes (when agent disabled) and trace/eval observability routes."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any

from falousi import proposals, trace, usage
from falousi.api.helpers import (
    EVAL_INTENTS,
    FORM_KINDS,
    TRACE_PAGE,
    TRACE_SNIPPET,
    Invalid,
    Response,
    _ApiHost,
    _empty,
    _json,
    _text,
    trace_filters,
    trace_view,
)
from falousi.domain import dates

_REPLAY_FIELDS = (
    "note",
    "merchant",
    "merchant_id",
    "merchant_key",
    "category",
    "category_id",
    "category_source",
    "category_confidence",
    "category_reason",
    "kind",
    "memory_rule_id",
    "memory_source",
)


def _compact_trace(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row["RowKey"],
        "name": row.get("name", ""),
        "source": row.get("source", ""),
        "ms": row.get("ms", 0),
        "usd": row.get("usd", 0.0),
        "errors": row.get("errors", ""),
        "created_utc": row.get("created_utc", ""),
        "status": row.get("status", ""),
    }


def _find_replay_row_key(trace_row: dict[str, Any], payload: dict[str, Any]) -> str:
    explicit = str(payload.get("row_key") or "").strip()
    if explicit:
        return explicit
    try:
        writes = json.loads(trace_row.get("writes") or "[]")
    except ValueError:
        writes = []
    for item in writes if isinstance(writes, list) else ():
        if isinstance(item, str) and item.startswith("transactions/"):
            return item.split("/", 1)[1]
    return ""


def _replay_snapshot(row: dict[str, Any]) -> dict[str, Any]:
    return {field: row.get(field, "") for field in _REPLAY_FIELDS}


def _merge_cat_preview(row_after_mem: dict[str, Any], cat_res: dict[str, Any]) -> dict[str, Any]:
    after = dict(row_after_mem)
    if cat_res.get("category_id") or cat_res.get("category"):
        after.update(
            {
                "category": cat_res.get("category") or after.get("category", ""),
                "category_id": cat_res.get("category_id") or after.get("category_id", ""),
                "category_source": cat_res.get("source") or after.get("category_source", ""),
                "category_confidence": cat_res.get("confidence", 0.0),
                "category_reason": cat_res.get("reason", ""),
            }
        )
    return after


def _replay_diff(before: dict[str, Any], after: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {"field": field, "before": before.get(field), "after": after.get(field)}
        for field in _REPLAY_FIELDS
        if before.get(field) != after.get(field)
    ]


def _extract_graph_span(children: list[dict[str, Any]], name: str) -> dict[str, Any] | None:
    return next((span for span in children if span.get("name") == name), None)


class AgentRoutesMixin(_ApiHost):
    """Handle fallback proposal routes and request traces / eval cases."""

    def _fallback_inbox(self, *, now: datetime, **_: Any) -> Response:
        open_props = [
            {
                "id": row["RowKey"],
                "type": row["type"],
                "payload": json.loads(row["payload"]),
                "reason": row["reason"],
            }
            for row in self.store.rows("proposals", "status eq 'open'")
        ]
        return _json(
            {
                "proposals": open_props,
                "runs": [],
                "insight": "",
                "notes": [],
                "followups": [],
                "usage": {
                    "usd": round(usage.month_usd(self.store, now), 2),
                    "cap": usage.cap_usd(),
                    "over": usage.over_cap(self.store, now),
                },
            }
        )

    def _fallback_approve(self, key: str, *, now: datetime, **_: Any) -> Response:
        row = self.store.get("proposals", key)
        if not row or row["status"] != "open":
            return _empty(404)
        try:
            proposals.apply(self.core, row["type"], json.loads(row["payload"]), now)
        except ValueError as error:
            raise Invalid(str(error)) from error
        self.store.merge("proposals", key, {"status": "approved"})
        return _json({"ok": True})

    def _fallback_reject(self, key: str, *, now: datetime | None = None, **_: Any) -> Response:
        row = self.store.get("proposals", key)
        if not row:
            return _empty(404)
        if row.get("status") == "open":
            proposals.on_reject(
                self.core, row["type"], json.loads(row["payload"]), now or datetime.now(dates.TZ)
            )
        self.store.merge("proposals", key, {"status": "rejected"})
        return _json({"ok": True})

    def _trace_id(self, value: str | None) -> str:
        if not self.traces or not trace.TRACE_ID.fullmatch(value or ""):
            raise Invalid("trace")
        return str(value)

    def traces_page(self, *, query: dict[str, Any], **_: Any) -> Response:
        after = query.get("after", "")
        if after:
            self._trace_id(after)
        if not self.traces:
            return _json({"traces": [], "next": ""})
        rows, after = self.traces.page(after, TRACE_PAGE, *trace_filters(query))
        return _json({"traces": [trace_view(row, TRACE_SNIPPET) for row in rows], "next": after})

    def trace_stats(self, *, query: dict[str, Any], now: datetime, **_: Any) -> Response:
        days_str = query.get("days", "30")
        if days_str not in ("7", "30", "90"):
            raise Invalid("days")
        days = int(days_str)
        today = now.astimezone(dates.TZ).date()
        rows = self.traces.since((today - timedelta(days=days)).isoformat()) if self.traces else []
        figures = trace.stats(rows, today, days)
        return _json(
            figures
            | {"month_usd": round(usage.month_usd(self.store, now), 4), "cap_usd": usage.cap_usd()}
        )

    def trace_detail(self, trace_id: str, **_: Any) -> Response:
        tid = self._trace_id(trace_id)
        row = self.traces.row(tid)
        root = None if row.get("status") == "outsider" else self.traces.tree(tid)["root"]
        parent_summary = self._load_parent_summary(str(row.get("parent") or ""))
        children = (
            self.traces.children(tid, parent_created_utc=str(row.get("created_utc") or ""))
            if hasattr(self.traces, "children")
            else []
        )
        extra = {
            "writes": json.loads(row.get("writes") or "[]"),
            "corrections": json.loads(row.get("corrections") or "[]"),
            "parent_summary": parent_summary,
            "children": children,
        }
        return _json({"trace": trace_view(row) | extra, "root": root})

    def _load_parent_summary(self, parent_id: str) -> dict[str, Any] | None:
        if not parent_id or not trace.TRACE_ID.fullmatch(parent_id):
            return None
        try:
            return _compact_trace(self.traces.row(parent_id))
        except Exception:
            return None

    def replay_trace(self, trace_id: str, *, body: bytes, now: datetime, **_: Any) -> Response:
        """Dry-run memory & categorization graphs against a trace's linked transaction."""
        from falousi.categories.graph import run_categorize_graph
        from falousi.memory.graph import run_memory_graph

        tid = self._trace_id(trace_id)
        trace_row = self.traces.row(tid)
        payload = self._body(body) if body else {}
        row_key = _find_replay_row_key(trace_row, payload)
        if not row_key:
            return _json({"error": "no transaction linked"}, 400)
        tx = self.store.get("transactions", row_key)
        if not tx:
            return _json({"error": "entry not found"}, 404)
        force_ai = bool(payload.get("force_ai"))
        before = _replay_snapshot(tx)
        with trace.capture("replay") as cap, trace.system_writes():
            mem_res = run_memory_graph(
                self.core, dict(tx), now=now, dry_run=True, force_ai=force_ai
            )
            row_after_mem = dict(tx) | dict(mem_res.get("changes") or {})
            cat_res = run_categorize_graph(
                self.core, row_after_mem, now=now, dry_run=True, force_ai=force_ai
            )
        after = _replay_snapshot(_merge_cat_preview(row_after_mem, cat_res))
        cap_children = cap.document()["root"]["children"]
        return _json(
            {
                "ok": True,
                "entry_id": row_key,
                "before": before,
                "after": after,
                "diff": _replay_diff(before, after),
                "memory_result": mem_res,
                "categorize_result": cat_res,
                "memory_graph": _extract_graph_span(cap_children, "memory_graph"),
                "categorize_graph": _extract_graph_span(cap_children, "categorize_graph"),
            }
        )

    def flag_trace(self, trace_id: str, *, body: bytes, **_: Any) -> Response:
        note = _text(self._body(body).get("note", ""), "note", 1000)
        self.traces.mark(self._trace_id(trace_id), "bad", note=note)
        return _json({"ok": True})

    def save_eval_case(self, trace_id: str, *, body: bytes, **_: Any) -> Response:
        data = self._body(body)
        intent = data.get("intent")
        if intent not in EVAL_INTENTS:
            raise Invalid("intent")
        amounts = data.get("amounts") or []
        if not isinstance(amounts, list) or not all(
            isinstance(value, (int, float)) and value > 0 for value in amounts
        ):
            raise Invalid("amounts")
        offset = int(data.get("date_offset_days") or 0)
        if not -7 <= offset <= 0:
            raise Invalid("date_offset_days")
        case: dict[str, Any] = {
            "text": _text(data.get("text"), "text", 500, True),
            "intent": intent,
            "amounts": amounts,
            "date_offset_days": offset,
        }
        if data.get("kind"):
            if data["kind"] not in FORM_KINDS:
                raise Invalid("kind")
            case["kind"] = data["kind"]
        case_id = self.traces.save_case(self._trace_id(trace_id), case)
        return _json({"id": case_id})

    def eval_cases(self, **_: Any) -> Response:
        return _json({"cases": self.traces.list_cases() if self.traces else []})

    def eval_case_audio(self, case_id: str, **_: Any) -> Response:
        data, content_type = self.traces.case_audio(self._trace_id(case_id))
        if not content_type.startswith("audio/"):
            content_type = "application/octet-stream"
        return Response(
            200, data, headers={"Content-Disposition": "attachment"}, content_type=content_type
        )

    def delete_eval_case(self, case_id: str, **_: Any) -> Response:
        self.traces.delete_case(self._trace_id(case_id))
        return _json({"deleted": case_id})

    def clear_trace_flag(self, trace_id: str, **_: Any) -> Response:
        self.traces.clear(self._trace_id(trace_id))
        return _json({"ok": True})

    def trace_media(self, trace_id: str, number: str, **_: Any) -> Response:
        data, content_type = self.traces.media(self._trace_id(trace_id), number)
        if content_type.startswith(("audio/", "image/")):
            return Response(
                200,
                data,
                headers={"Cache-Control": "private, max-age=86400"},
                content_type=content_type,
            )
        return Response(
            200,
            data,
            headers={"Content-Disposition": "attachment"},
            content_type="application/octet-stream",
        )

    def delete_trace(self, trace_id: str, **_: Any) -> Response:
        self.traces.delete(self._trace_id(trace_id))
        return _json({"deleted": trace_id})
