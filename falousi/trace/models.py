"""In-memory request trace models, scrubbing constants, and tree serialization."""

from __future__ import annotations

import json
import os
import re
import time
from collections.abc import Generator
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from falousi.domain import dates

TABLE = CONTAINER = "traces"
CASES = "evalcases"
PARTITION = "x"
SECRET_SETTINGS = (
    "TELEGRAM_BOT_TOKEN",
    "TELEGRAM_WEBHOOK_SECRET",
    "FOUNDRY_API_KEY",
    "CLERK_SECRET_KEY",
    "WEB_SESSION_SECRET",
    "INBOUND_EMAIL_SECRET",
    "INBOUND_SMS_SECRET",
    "TABLES_CONNECTION",
    "APPLICATIONINSIGHTS_CONNECTION_STRING",
)
SAFE_REDACTED_FIELDS = frozenset(
    {"status", "model", "tokens_in", "tokens_out", "usd", "read_only", "deployment"}
)
KEPT_HEADERS = {
    "content-type",
    "content-length",
    "x-message-id",
    "x-seconds",
    "x-lang",
    "origin",
    "user-agent",
}
TEXT_TYPES = ("application/json", "text/", "application/x-www-form-urlencoded")
DATA_URL = re.compile(r"(data:[\w/+.-]+;base64,)[A-Za-z0-9+/=]+")
MAX_TEXT = 4000
MAX_WRITES = 200
MAX_CORRECTIONS_CHARS = 30_000
SCAN_LIMIT = 5000
FLAGS = ("bad", "corrected", "failed", "unknown", "eval")
SOURCES = ("telegram", "web", "email", "job", "sms")
TRACE_ID = re.compile(r"\d{13}-[0-9a-f]{8}")


class Media:
    """Bytes worth keeping as a file: audio or screenshot."""

    def __init__(self, data: bytes | bytearray, content_type: str | None) -> None:
        self.data = bytes(data)
        self.content_type = content_type or "application/octet-stream"


class Span:
    """Single step node in a request trace tree."""

    def __init__(self, name: str, kind: str, fields: dict[str, Any], start: int) -> None:
        self.name = name
        self.kind = kind
        self.fields: dict[str, Any] = dict(fields)
        self.input: Any = None
        self.output: Any = None
        self.error: str | None = None
        self.children: list[Span] = []
        self.start = start
        self.ms: int | None = None


class Trace:
    """In-memory request trace accumulator."""

    def __init__(self, source: str, name: str, parent: str) -> None:
        from falousi.storage.store import time_key

        now = datetime.now(UTC)
        self.id = time_key(dates.epoch_ms(now), uuid4().hex[:8])
        self.source, self.parent, self.created = source, parent, now
        self.started = time.perf_counter()
        self.root = Span(name, "request", {}, 0)
        self.media: list[Media] = []
        self.text: list[str] = []
        self.writes: list[str] = []
        self.models: set[str] = set()
        self.usd = 0.0
        self.outsider = ""
        self.flags: set[str] = set()
        self.marks: list[tuple[str, str, dict[str, Any]]] = []
        self.dropped = False
        self.redacted = False
        self.secrets = [os.environ[n] for n in SECRET_SETTINGS if len(os.environ.get(n, "")) >= 8]

    def enable_redaction(self) -> None:
        """Strip user content and media blobs so only operational telemetry is persisted."""
        self.redacted = True
        self.media.clear()
        self.text.clear()
        self.marks.clear()

    def now_ms(self) -> int:
        return round((time.perf_counter() - self.started) * 1000)

    def scrub(self, text: str) -> str:
        for secret in self.secrets:
            text = text.replace(secret, "[secret]")
        return DATA_URL.sub(r"\1[kept as step media]", text)

    def plain(self, value: Any) -> Any:
        """JSON-ready copy with secrets scrubbed."""
        if isinstance(value, Media):
            if self.redacted:
                return {"redacted": True, "type": value.content_type, "bytes": len(value.data)}
            self.media.append(value)
            return {
                "media": len(self.media) - 1,
                "type": value.content_type,
                "bytes": len(value.data),
            }
        if isinstance(value, str):
            return self.scrub(value)
        if hasattr(value, "model_dump"):
            value = value.model_dump(mode="json")
        if isinstance(value, dict):
            return {self.scrub(str(key)): self.plain(item) for key, item in value.items()}
        if isinstance(value, list | tuple | set):
            return [self.plain(item) for item in value]
        if value is None or isinstance(value, bool | int | float):
            return value
        return self.scrub(str(value))

    def _span_doc(self, span: Span) -> dict[str, Any]:
        if self.redacted:
            safe_fields = {
                k: self.plain(v) for k, v in span.fields.items() if k in SAFE_REDACTED_FIELDS
            }
            name = (
                f"{span.name.split('/', 1)[0]}"
                if span.kind == "write" and "/" in span.name
                else self.scrub(span.name)
            )
            return {
                "name": name,
                "kind": span.kind,
                "start_ms": span.start,
                "ms": span.ms,
                "error": span.error,
                "fields": safe_fields,
                "input": None if span.input is None else "[redacted]",
                "output": None if span.output is None else "[redacted]",
                "children": [self._span_doc(child) for child in span.children],
            }
        return {
            "name": self.scrub(span.name),
            "kind": span.kind,
            "start_ms": span.start,
            "ms": span.ms,
            "error": span.error,
            "fields": self.plain(span.fields),
            "input": self.plain(span.input),
            "output": self.plain(span.output),
            "children": [self._span_doc(child) for child in span.children],
        }

    def spans(self, span: Span | None = None) -> Generator[Span]:
        node = span or self.root
        yield node
        for child in node.children:
            yield from self.spans(child)

    def drop(self) -> None:
        self.dropped = True

    def worth_saving(self) -> bool:
        if self.dropped:
            return False
        return bool(self.outsider or self.marks) or any(
            span.kind in ("http", "write", "graph", "model", "decision") or span.error
            for span in self.spans()
        )

    def step_stats(self) -> dict[str, list[Any]]:
        stats: dict[str, tuple[int, float]] = {}
        for span in self.spans():
            if span.kind in ("model", "agent", "tool", "graph"):
                name = "tools" if span.kind == "tool" else span.name.split(" ")[0]
                ms, usd = stats.get(name, (0, 0.0))
                stats[name] = (ms + (span.ms or 0), usd + span.fields.get("usd", 0))
        return {name: [ms, round(usd, 6)] for name, (ms, usd) in stats.items()}

    def document(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "source": self.source,
            "parent": self.parent,
            "created_utc": self.created.isoformat(),
            "root": self._span_doc(self.root),
        }

    def index(self) -> dict[str, Any]:
        errors = sorted({span.error for span in self.spans() if span.error})
        row: dict[str, Any] = {
            "PartitionKey": PARTITION,
            "RowKey": self.id,
            "source": self.source,
            "name": self.scrub(self.root.name),
            "status": "outsider" if self.outsider else "error" if errors else "ok",
            "created_utc": self.created.isoformat(),
            "ms": self.root.ms or 0,
        }
        if self.outsider:
            return row | {"reason": self.outsider}
        flags = self.flags | ({"failed"} if errors else set())
        writes = (
            [w.split("/", 1)[0] for w in self.writes[:MAX_WRITES]]
            if self.redacted
            else self.writes[:MAX_WRITES]
        )
        return row | {
            "flags": ",".join(sorted(flags)),
            "flagged": bool(flags),
            "parent": self.parent,
            "errors": ",".join(errors),
            "usd": self.usd,
            "models": ",".join(sorted(self.models)),
            "steps": sum(1 for _ in self.spans()) - 1,
            "media": 0 if self.redacted else len(self.media),
            "text": "" if self.redacted else self.scrub("\n".join(self.text))[:MAX_TEXT],
            "writes": json.dumps(writes, ensure_ascii=False),
            "stepstats": json.dumps(self.step_stats()),
        }
