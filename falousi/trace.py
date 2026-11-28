"""Request traces for the owner: one tree of steps per request, with full content (docs/DECISIONS.md, 2026-11-04).

A trace keeps transcripts, amounts, audio and screenshots, forever. It must never keep a secret: every known secret
value is scrubbed from every string, and only allowlisted headers are kept. Tracing never breaks a request: with no
trace running every call here is a no-op, and a failed save is logged by error class only.
"""

import base64
import json
import logging
import math
import os
import re
import time
from collections import defaultdict
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from falousi import dates

log = logging.getLogger(__name__)
TABLE = CONTAINER = "traces"
CASES = "evalcases"
PARTITION = "x"
SECRET_SETTINGS = (
    "TELEGRAM_BOT_TOKEN",
    "TELEGRAM_WEBHOOK_SECRET",
    "FOUNDRY_API_KEY",
    "WEB_SESSION_SECRET",
    "WEB_PASSWORD_HASH",
    "INBOUND_EMAIL_SECRET",
    "INBOUND_SMS_SECRET",
    "TABLES_CONNECTION",
    "APPLICATIONINSIGHTS_CONNECTION_STRING",
)
KEPT_HEADERS = {"content-type", "content-length", "x-message-id", "x-seconds", "x-lang", "origin", "user-agent"}
TEXT_TYPES = ("application/json", "text/", "application/x-www-form-urlencoded")
# Screenshots sent to the model are kept once, as the reader step's media, not again inside the request text.
DATA_URL = re.compile(r"(data:[\w/+.-]+;base64,)[A-Za-z0-9+/=]+")
MAX_TEXT = 4000
MAX_WRITES = 200
MAX_CORRECTIONS_CHARS = 30_000
SCAN_LIMIT = 5000
FLAGS = ("bad", "corrected", "failed", "unknown", "eval")
SOURCES = ("telegram", "web", "email", "job", "sms")
TRACE_ID = re.compile(r"\d{13}-[0-9a-f]{8}")

_trace = ContextVar("trace", default=None)
_span = ContextVar("span", default=None)


class Media:
    """Bytes worth keeping as a file: audio, a screenshot."""

    def __init__(self, data, content_type):
        self.data, self.content_type = bytes(data), content_type or "application/octet-stream"


class Span:
    def __init__(self, name, kind, fields, start):
        self.name, self.kind, self.fields = name, kind, dict(fields)
        self.input = self.output = self.error = None
        self.children = []
        self.start = start
        self.ms = None


class Trace:
    def __init__(self, source, name, parent):
        from falousi.store import time_key  # here, because store imports this module

        now = datetime.now(UTC)
        self.id = time_key(dates.epoch_ms(now), uuid4().hex[:8])
        self.source, self.parent, self.created = source, parent, now
        self.started = time.perf_counter()
        self.root = Span(name, "request", {}, 0)
        self.media, self.text, self.writes, self.models = [], [], [], set()
        self.usd, self.outsider = 0.0, ""
        self.flags, self.marks = set(), []
        self.dropped = False
        self.secrets = [os.environ[name] for name in SECRET_SETTINGS if len(os.environ.get(name, "")) >= 8]

    def now_ms(self):
        return round((time.perf_counter() - self.started) * 1000)

    def scrub(self, text):
        for secret in self.secrets:
            text = text.replace(secret, "[secret]")
        return DATA_URL.sub(r"\1[kept as step media]", text)

    def plain(self, value):
        """JSON-ready copy with secrets scrubbed. Media becomes a reference to its file."""
        if isinstance(value, Media):
            self.media.append(value)
            return {"media": len(self.media) - 1, "type": value.content_type, "bytes": len(value.data)}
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

    def _span_doc(self, span):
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

    def spans(self, span=None):
        span = span or self.root
        yield span
        for child in span.children:
            yield from self.spans(child)

    def drop(self):
        """Discard this trace immediately (e.g. non-money SMS with no trace stored)."""
        self.dropped = True

    def worth_saving(self):
        """Page loads, cached translations and idle ticks leave nothing: no outbound call, no write, no error."""
        if self.dropped:
            return False
        return bool(self.outsider or self.marks) or any(span.kind in ("http", "write") or span.error for span in self.spans())

    def step_stats(self):
        """Time and cost of the steps the dashboards follow, summed per trace. Agent runs count as one step."""
        stats = {}
        for span in self.spans():
            if span.kind in ("model", "agent", "tool", "graph"):
                name = "tools" if span.kind == "tool" else span.name.split(" ")[0]
                ms, usd = stats.get(name, (0, 0.0))
                stats[name] = (ms + (span.ms or 0), usd + span.fields.get("usd", 0))
        return {name: [ms, round(usd, 6)] for name, (ms, usd) in stats.items()}

    def document(self):
        return {"id": self.id, "source": self.source, "parent": self.parent, "created_utc": self.created.isoformat(), "root": self._span_doc(self.root)}

    def index(self):
        """The searchable row. An outsider's row holds when and why, never what they sent."""
        errors = sorted({span.error for span in self.spans() if span.error})
        row = {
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
        return row | {
            "flags": ",".join(sorted(flags)),
            "flagged": bool(flags),
            "parent": self.parent,
            "errors": ",".join(errors),
            "usd": self.usd,
            "models": ",".join(sorted(self.models)),
            "steps": sum(1 for _ in self.spans()) - 1,
            "media": len(self.media),
            "text": self.scrub("\n".join(self.text))[:MAX_TEXT],
            "writes": json.dumps(self.writes[:MAX_WRITES], ensure_ascii=False),
            "stepstats": json.dumps(self.step_stats()),
        }


class Sink:
    """Where traces go: an index row in the `traces` table, the tree and media in the `traces` blob container."""

    SLOW_SAVE_MS = 100.0
    OFFLOAD_MAX_BYTES = 48_000

    def __init__(self, table, container, cases):
        self.table, self.container, self.cases = table, container, cases
        self.last_save_ms = 0.0

    def create(self):
        """For local storage. In Azure the runbook creates them."""
        from azure.core.exceptions import ResourceExistsError

        for create in (self.table.create_table, self.container.create_container, self.cases.create_table):
            try:
                create()
            except ResourceExistsError:
                pass

    def prepare(self, trace):
        document = b""
        media = []
        if not trace.outsider:
            document = json.dumps(trace.document(), ensure_ascii=False).encode("utf-8")  # fills trace.media
            media = [(number, item.data, item.content_type) for number, item in enumerate(trace.media)]
        return {
            "id": trace.id,
            "outsider": bool(trace.outsider),
            "index": trace.index(),
            "document": document,
            "media": media,
            "marks": list(trace.marks),
        }

    def offload_payload(self, prepared):
        payload = {
            "id": prepared["id"],
            "outsider": prepared["outsider"],
            "index": prepared["index"],
            "document": prepared["document"].decode("utf-8") if prepared["document"] else "",
            "media": [
                {"number": number, "data": base64.b64encode(data).decode("ascii"), "content_type": content_type}
                for number, data, content_type in prepared["media"]
            ],
            "marks": prepared["marks"],
        }
        if len(json.dumps(payload, ensure_ascii=False).encode("utf-8")) > self.OFFLOAD_MAX_BYTES:
            return None
        return payload

    def write_prepared(self, prepared):
        from azure.storage.blob import ContentSettings

        started = time.perf_counter_ns()
        if not prepared["outsider"]:
            for number, data, content_type in prepared["media"]:
                self.container.upload_blob(
                    f"{prepared['id']}/{number}", data, overwrite=True, content_settings=ContentSettings(content_type=content_type)
                )
            self.container.upload_blob(
                f"{prepared['id']}/trace.json", prepared["document"], overwrite=True, content_settings=ContentSettings(content_type="application/json")
            )
        self.table.upsert_entity(prepared["index"])  # last, so every listed trace has its tree
        for trace_id, flag, detail in prepared["marks"]:
            try:
                self.mark(trace_id, flag, detail)
            except Exception as error:  # noqa: BLE001
                log.error("trace mark failed: %s", type(error).__name__)
        elapsed_ms = round((time.perf_counter_ns() - started) / 1_000_000, 2)
        self.last_save_ms = elapsed_ms
        return elapsed_ms

    def write_offloaded(self, payload):
        doc = payload.get("document")
        if isinstance(doc, dict):
            doc_bytes = json.dumps(doc, ensure_ascii=False).encode("utf-8")
        elif doc:
            doc_bytes = doc.encode("utf-8")
        else:
            doc_bytes = b""
        return self.write_prepared(
            {
                "id": payload["id"],
                "outsider": bool(payload.get("outsider")),
                "index": payload["index"],
                "document": doc_bytes,
                "media": [
                    (item["number"], base64.b64decode(item["data"]), item["content_type"])
                    for item in payload.get("media", ())
                ],
                "marks": payload.get("marks", []),
            }
        )

    def save(self, trace):
        return self.write_prepared(self.prepare(trace))

    # Flags. A flag only adds to the index row; the tree is never rewritten.

    def mark(self, trace_id, flag, detail=None, note=None):
        row = self.table.get_entity(PARTITION, trace_id)
        flags = {name for name in row.get("flags", "").split(",") if name} | {flag}
        fields = {"PartitionKey": PARTITION, "RowKey": trace_id, "flags": ",".join(sorted(flags)), "flagged": True}
        if note is not None:
            fields["note"] = note
        if detail is not None:
            corrections = json.loads(row.get("corrections") or "[]") + [detail]
            while len(corrections) > 1 and len(json.dumps(corrections, ensure_ascii=False)) > MAX_CORRECTIONS_CHARS:
                corrections.pop(0)  # keep the newest
            fields["corrections"] = json.dumps(corrections, ensure_ascii=False)[:MAX_CORRECTIONS_CHARS]
        self.table.upsert_entity(fields)

    # Eval cases: copied out of the trace, so deleting the trace keeps them.

    def save_case(self, trace_id, case):
        """Store one expected answer. The trace's voice note, if any, is copied next to it."""
        from azure.storage.blob import ContentSettings

        case_id = trace_id
        audio = None
        tree = self.tree(trace_id)["root"]
        hearing = next((span for span in _walk(tree) if span["name"] == "speech_to_text"), None)
        media = (hearing or {}).get("input") or {}
        if isinstance(media, dict) and "media" in media:
            data, content_type = self.media(trace_id, media["media"])
            audio = f"evals/{case_id}"
            self.container.upload_blob(audio, data, overwrite=True, content_settings=ContentSettings(content_type=content_type))
        row = {"PartitionKey": "e", "RowKey": case_id, "case": json.dumps(case, ensure_ascii=False), "audio": audio or "", "trace": trace_id}
        self.cases.upsert_entity(row)
        self.mark(trace_id, "eval")
        return case_id

    def list_cases(self):
        return [json.loads(row["case"]) | {"id": row["RowKey"], "audio": bool(row.get("audio"))} for row in self.cases.list_entities()]

    def _download(self, name, default_type):
        blob = self.container.download_blob(name)
        return blob.readall(), blob.properties.content_settings.content_type or default_type

    def case_audio(self, case_id):
        return self._download(f"evals/{case_id}", "audio/ogg")

    def delete_case(self, case_id):
        row = self.cases.get_entity("e", case_id)
        if row.get("audio"):
            self.container.delete_blob(row["audio"])
        self.cases.delete_entity("e", case_id)

    def clear(self, trace_id):
        """Reviewed: flags and note go, the correction history stays."""
        self.table.get_entity(PARTITION, trace_id)  # 404 for a trace that does not exist
        self.table.upsert_entity({"PartitionKey": PARTITION, "RowKey": trace_id, "flags": "", "flagged": False, "note": ""})

    # Reading, for the viewer. Ids are checked against TRACE_ID by the caller.

    def page(self, after="", limit=50, where=(), keep=None):
        """Newest first, up to `limit` rows older than `after` that pass `where` (OData, from checked values) and `keep`.

        Returns (rows, next). Text search runs in Python over index rows only.
        ponytail: a search scans at most SCAN_LIMIT rows per page; add a search index if years of traces make that slow."""
        clauses = [f"PartitionKey eq '{PARTITION}'", *([f"RowKey gt '{after}'"] if after else []), *where]
        found, last = [], ""
        for scanned, row in enumerate(self.table.query_entities(" and ".join(clauses), results_per_page=200), 1):
            last = row["RowKey"]
            if keep is None or keep(row):
                found.append(row)
            if len(found) == limit or scanned == SCAN_LIMIT:
                return found, last
        return found, ""

    def since(self, day):
        """Index rows created on or after a UTC day, for the dashboards."""
        return list(self.table.query_entities(f"PartitionKey eq '{PARTITION}' and created_utc ge '{day}'"))

    def row(self, trace_id):
        return self.table.get_entity(PARTITION, trace_id)

    def tree(self, trace_id):
        return json.loads(self.container.download_blob(f"{trace_id}/trace.json").readall())

    def media(self, trace_id, number):
        return self._download(f"{trace_id}/{number}", "")

    def delete(self, trace_id):
        for name in self.container.list_blob_names(name_starts_with=f"{trace_id}/"):
            self.container.delete_blob(name)
        self.table.delete_entity(PARTITION, trace_id)

    def wipe(self):
        """Erase all trace index rows, eval cases, and stored trace/eval blobs."""
        from azure.core.exceptions import ResourceNotFoundError

        from falousi.store import delete_all_entities

        delete_all_entities(self.table)
        delete_all_entities(self.cases)
        try:
            names = list(self.container.list_blob_names())
        except ResourceNotFoundError:
            return
        for name in names:
            try:
                self.container.delete_blob(name)
            except ResourceNotFoundError:
                pass


def connect():
    from azure.data.tables import TableClient
    from azure.storage.blob import ContainerClient

    connection = os.environ.get("TABLES_CONNECTION")
    if connection:
        return Sink(
            TableClient.from_connection_string(connection, TABLE),
            ContainerClient.from_connection_string(connection, CONTAINER),
            TableClient.from_connection_string(connection, CASES),
        )
    from azure.identity import DefaultAzureCredential

    url, credential = os.environ["TABLES_ACCOUNT_URL"], DefaultAzureCredential()
    blobs = url.replace(".table.", ".blob.")
    return Sink(
        TableClient(url, TABLE, credential=credential),
        ContainerClient(blobs, CONTAINER, credential=credential),
        TableClient(url, CASES, credential=credential),
    )


@contextmanager
def request(sink, source, name, input=None, parent="", offload=None, timing=None):
    """The root of one trace. Saved when it ends, after the work and the reply, whatever happened."""
    trace = Trace(source, name, parent)
    if sink is None:
        yield trace  # detached: nothing records into it and it is never saved
        return
    trace.root.input = input
    tokens = _trace.set(trace), _span.set(trace.root)
    try:
        yield trace
    except BaseException as error:
        trace.root.error = type(error).__name__
        raise
    finally:
        trace.root.ms = trace.now_ms()
        _span.reset(tokens[1])
        _trace.reset(tokens[0])
        if trace.worth_saving():
            started = time.perf_counter_ns()
            try:
                slow_threshold = getattr(sink, "SLOW_SAVE_MS", 100.0)
                queued = False
                if offload is not None and getattr(sink, "last_save_ms", 0.0) > slow_threshold:
                    prepared = sink.prepare(trace)
                    payload = sink.offload_payload(prepared)
                    if payload is not None and offload(payload):
                        took = round((time.perf_counter_ns() - started) / 1_000_000, 2)
                        queued = True
                    else:
                        took = sink.write_prepared(prepared)
                else:
                    took = sink.save(trace)
                elapsed_ms = took if isinstance(took, (int, float)) else round((time.perf_counter_ns() - started) / 1_000_000, 2)
                if timing is not None:
                    timing.update({"ms": elapsed_ms, "queued": queued})
            except Exception as error:  # noqa: BLE001
                log.error("trace save failed: %s", type(error).__name__)


@contextmanager
def step(name, kind="step", input=None, **fields):
    """A child step. Set `.output` on what it yields. An exception passing through is recorded by class."""
    trace, parent = _trace.get(), _span.get()
    span = Span(name, kind, fields, trace.now_ms() if trace else 0)
    span.input = input
    if trace is None:
        yield span
        return
    parent.children.append(span)
    token = _span.set(span)
    try:
        yield span
    except BaseException as error:
        span.error = type(error).__name__
        raise
    finally:
        span.ms = trace.now_ms() - span.start
        _span.reset(token)


def write(table, row, action, fields=None):
    trace = _trace.get()
    if trace is None:
        return
    trace.writes.append(f"{table}/{row}")
    span = Span(f"{action} {table}/{row}", "write", {}, trace.now_ms())
    span.input, span.ms = fields, 0
    _span.get().children.append(span)


def cost(deployment, tokens_in, tokens_out, usd):
    trace, span = _trace.get(), _span.get()
    if trace is None:
        return
    trace.usd += usd
    trace.models.add(deployment)
    for key, value in (("tokens_in", tokens_in), ("tokens_out", tokens_out), ("usd", usd)):
        span.fields[key] = span.fields.get(key, 0) + value
    span.fields["model"] = deployment


def _walk(span):
    yield span
    for child in span.get("children", []):
        yield from _walk(child)


def percentile(values, share):
    """Nearest rank: the smallest value with at least `share` of the values at or below it."""
    ordered = sorted(values)
    return ordered[max(0, math.ceil(share * len(ordered)) - 1)]


def stats(rows, today, days):
    """Dashboard numbers per Cairo day for the last `days` days ending `today`: volume, cost and quality, and p50/p95
    time per step. All the math happens here, so the screen only draws."""
    from falousi.dates import local_date

    names = [(today - timedelta(days=back)).isoformat() for back in range(days - 1, -1, -1)]
    volume = {day: dict.fromkeys((*SOURCES, "outsider"), 0) for day in names}
    cost = {day: defaultdict(float) for day in names}
    quality = {day: dict.fromkeys(("traces", "errors", "unknown", "corrected", "bad"), 0) for day in names}
    times = defaultdict(list)
    for row in rows:
        day = local_date(datetime.fromisoformat(row["created_utc"]))
        if day not in volume:
            continue
        if row.get("status") == "outsider":
            volume[day]["outsider"] += 1
            continue
        volume[day][row["source"]] = volume[day].get(row["source"], 0) + 1
        counts = quality[day]
        counts["traces"] += 1
        counts["errors"] += row.get("status") == "error"
        for name in ("unknown", "corrected", "bad"):
            counts[name] += name in row.get("flags", "").split(",")
        steps = json.loads(row.get("stepstats") or "{}")
        for name, (ms, usd) in steps.items():
            times[name].append(ms)
            cost[day][name] += usd
        other = row.get("usd", 0) - sum(usd for _, usd in steps.values())
        if other > 1e-9:  # traces saved before step stats existed
            cost[day]["other"] += other
        times[f"request · {row['source']}"].append(row.get("ms", 0))
    return {
        "days": names,
        "volume": [{"day": day} | volume[day] for day in names],
        "cost": [{"day": day, "total": round(sum(cost[day].values()), 6)} | {k: round(v, 6) for k, v in cost[day].items()} for day in names],
        "quality": [{"day": day} | quality[day] for day in names],
        "speed": sorted(
            ({"step": name, "count": len(ms), "p50": percentile(ms, 0.5), "p95": percentile(ms, 0.95)} for name, ms in times.items()),
            key=lambda item: -item["p95"],
        ),
    }


def flag(name):
    """Flag the running trace, such as unknown when the parser gave up."""
    trace = _trace.get()
    if trace is not None:
        trace.flags.add(name)


def mark(trace_id, flag, detail=None):
    """Flag another, earlier trace when this one changes what it made. Applied when this trace is saved."""
    trace = _trace.get()
    if trace is not None and trace_id and trace_id != trace.id:
        trace.marks.append((trace_id, flag, trace.plain(detail | {"by": trace.id}) if detail else {"by": trace.id}))


def searchable(text):
    trace = _trace.get()
    if trace is not None and text and text not in trace.text:
        trace.text.append(text)


def label(name):
    """Name the trace by what it turned out to be, such as voice or command."""
    trace = _trace.get()
    if trace is not None:
        trace.root.name = name


def outsider(reason):
    """Keep only when and why: an outsider's content never reaches storage."""
    trace = _trace.get()
    if trace is not None:
        trace.outsider = reason


def drop():
    """Discard the active trace completely so nothing reaches storage (e.g. non-money SMS)."""
    trace = _trace.get()
    if trace is not None:
        trace.drop()


def current_id():
    trace = _trace.get()
    return trace.id if trace else ""


def body(content_type, data):
    """Text bodies as text or JSON. Binary bodies by size only: steps keep the media that matters."""
    if not data:
        return None
    content_type = (content_type or "").lower()
    if content_type.startswith("application/json"):
        try:
            return json.loads(data)
        except ValueError:
            pass
    if content_type.startswith(TEXT_TYPES):
        return data.decode("utf-8", errors="replace")
    return {"type": content_type, "bytes": len(data)}


def headers(given):
    return {name.lower(): value for name, value in given.items() if name.lower() in KEPT_HEADERS}


def watch(http):
    """Every outbound call on this client (Foundry, speech, Telegram) becomes a step with both bodies."""
    http.event_hooks = {"request": [_http_sent], "response": [_http_step]}


def _http_sent(request):
    request.extensions["falousi_sent"] = time.perf_counter()  # not "trace": httpcore uses that key


def _http_step(response):
    trace = _trace.get()
    if trace is None:
        return
    try:
        response.read()
        request = response.request
        took = round((time.perf_counter() - request.extensions.get("falousi_sent", time.perf_counter())) * 1000)
        span = Span(f"{request.method} {request.url.host}{request.url.path}", "http", {"status": response.status_code}, trace.now_ms() - took)
        span.ms = took
        sent_type = request.headers.get("content-type", "")
        span.input = body(sent_type, request.content) if sent_type.startswith(TEXT_TYPES) else {"type": sent_type, "bytes": int(request.headers.get("content-length") or 0)}
        span.output = body(response.headers.get("content-type", ""), response.content)
        _span.get().children.append(span)
    except Exception as error:  # noqa: BLE001
        log.error("trace http step failed: %s", type(error).__name__)
