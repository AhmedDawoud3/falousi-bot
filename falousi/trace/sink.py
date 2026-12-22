"""Azure Table + Blob sink for request traces and eval cases."""

from __future__ import annotations

import base64
import contextlib
import json
import logging
import os
import time
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from itertools import islice
from typing import Any

from falousi.domain import dates
from falousi.storage.tables import record_storage_read
from falousi.trace.models import (
    CASES,
    CONTAINER,
    MAX_CORRECTIONS_CHARS,
    PARTITION,
    SCAN_LIMIT,
    TABLE,
    TRACE_ID,
    Trace,
)
from falousi.trace.stats import _walk

log = logging.getLogger(__name__)


class Sink:
    """Persist trace index rows, full JSON trees, media blobs, and eval cases."""

    SLOW_SAVE_MS = 100.0
    OFFLOAD_MAX_BYTES = 48_000
    OUTSIDER_DAILY_CAP = 25

    def __init__(self, table: Any, container: Any, cases: Any) -> None:
        self.table, self.container, self.cases = table, container, cases
        self.last_save_ms = 0.0
        self._outsider_day = ""
        self._outsider_count = 0

    def create(self) -> None:
        from azure.core.exceptions import ResourceExistsError

        for creator in (
            self.table.create_table,
            self.container.create_container,
            self.cases.create_table,
        ):
            with contextlib.suppress(ResourceExistsError):
                creator()

    def prepare(self, traced: Trace) -> dict[str, Any]:
        document = b""
        media: list[tuple[int, bytes, str]] = []
        if not traced.outsider:
            document = json.dumps(traced.document(), ensure_ascii=False).encode("utf-8")
            media = [
                (number, item.data, item.content_type) for number, item in enumerate(traced.media)
            ]
        return {
            "id": traced.id,
            "outsider": bool(traced.outsider),
            "index": traced.index(),
            "document": document,
            "media": media,
            "marks": list(traced.marks),
        }

    def offload_payload(self, prepared: dict[str, Any]) -> dict[str, Any] | None:
        payload = {
            "id": prepared["id"],
            "outsider": prepared["outsider"],
            "index": prepared["index"],
            "document": prepared["document"].decode("utf-8") if prepared["document"] else "",
            "media": [
                {
                    "number": number,
                    "data": base64.b64encode(data).decode("ascii"),
                    "content_type": content_type,
                }
                for number, data, content_type in prepared["media"]
            ],
            "marks": prepared["marks"],
        }
        if len(json.dumps(payload, ensure_ascii=False).encode("utf-8")) > self.OFFLOAD_MAX_BYTES:
            return None
        return payload

    def _allow_outsider(self, created_utc: str) -> bool:
        day = dates.local_date(datetime.fromisoformat(created_utc))
        if day != self._outsider_day:
            day_start_utc = datetime.fromtimestamp(dates.day_start_ms(day) / 1000, UTC).isoformat()
            self._outsider_day = day
            query = (
                f"PartitionKey eq '{PARTITION}' and status eq 'outsider' "
                f"and created_utc ge '{day_start_utc}'"
            )
            existing = self.table.query_entities(
                query,
                select=["RowKey"],
                results_per_page=self.OUTSIDER_DAILY_CAP,
            )
            self._outsider_count = sum(1 for _ in islice(existing, self.OUTSIDER_DAILY_CAP))
        if self._outsider_count >= self.OUTSIDER_DAILY_CAP:
            return False
        self._outsider_count += 1
        return True

    def write_prepared(self, prepared: dict[str, Any]) -> float:
        from azure.storage.blob import ContentSettings

        started = time.perf_counter_ns()
        if not prepared["outsider"]:
            for number, data, content_type in prepared["media"]:
                self.container.upload_blob(
                    f"{prepared['id']}/{number}",
                    data,
                    overwrite=True,
                    content_settings=ContentSettings(content_type=content_type),
                )
            self.container.upload_blob(
                f"{prepared['id']}/trace.json",
                prepared["document"],
                overwrite=True,
                content_settings=ContentSettings(content_type="application/json"),
            )
        if not prepared["outsider"] or self._allow_outsider(prepared["index"]["created_utc"]):
            self.table.upsert_entity(prepared["index"])
        for trace_id, flag_name, detail in prepared["marks"]:
            try:
                self.mark(trace_id, flag_name, detail)
            except Exception as error:
                log.error("trace mark failed: %s", type(error).__name__)
        elapsed_ms = round((time.perf_counter_ns() - started) / 1_000_000, 2)
        self.last_save_ms = elapsed_ms
        return elapsed_ms

    def write_offloaded(self, payload: dict[str, Any]) -> float:
        doc = payload.get("document")
        if isinstance(doc, dict):
            doc_bytes = json.dumps(doc, ensure_ascii=False).encode("utf-8")
        elif isinstance(doc, str) and doc:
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

    def save(self, traced: Trace) -> float:
        return self.write_prepared(self.prepare(traced))

    def mark(
        self,
        trace_id: str,
        flag_name: str,
        detail: dict[str, Any] | None = None,
        note: str | None = None,
    ) -> None:
        row = self.table.get_entity(PARTITION, trace_id)
        flags = {name for name in row.get("flags", "").split(",") if name} | {flag_name}
        fields: dict[str, Any] = {
            "PartitionKey": PARTITION,
            "RowKey": trace_id,
            "flags": ",".join(sorted(flags)),
            "flagged": True,
        }
        if note is not None:
            fields["note"] = note
        if detail is not None:
            corrections = [*json.loads(row.get("corrections") or "[]"), detail]
            while (
                len(corrections) > 1
                and len(json.dumps(corrections, ensure_ascii=False)) > MAX_CORRECTIONS_CHARS
            ):
                corrections.pop(0)
            fields["corrections"] = json.dumps(corrections, ensure_ascii=False)[
                :MAX_CORRECTIONS_CHARS
            ]
        self.table.upsert_entity(fields)

    def save_case(self, trace_id: str, case: dict[str, Any]) -> str:
        from azure.storage.blob import ContentSettings

        case_id = trace_id
        audio = None
        tree = self.tree(trace_id)["root"]
        hearing = next((span for span in _walk(tree) if span["name"] == "speech_to_text"), None)
        media = (hearing or {}).get("input") or {}
        if isinstance(media, dict) and "media" in media:
            data, content_type = self.media(trace_id, media["media"])
            audio = f"evals/{case_id}"
            self.container.upload_blob(
                audio,
                data,
                overwrite=True,
                content_settings=ContentSettings(content_type=content_type),
            )
        row = {
            "PartitionKey": "e",
            "RowKey": case_id,
            "case": json.dumps(case, ensure_ascii=False),
            "audio": audio or "",
            "trace": trace_id,
        }
        self.cases.upsert_entity(row)
        self.mark(trace_id, "eval")
        return case_id

    def list_cases(self) -> list[dict[str, Any]]:
        return [
            json.loads(row["case"]) | {"id": row["RowKey"], "audio": bool(row.get("audio"))}
            for row in self.cases.list_entities()
        ]

    def _download(self, name: str, default_type: str) -> tuple[bytes, str]:
        blob = self.container.download_blob(name)
        return blob.readall(), blob.properties.content_settings.content_type or default_type

    def case_audio(self, case_id: str) -> tuple[bytes, str]:
        return self._download(f"evals/{case_id}", "audio/ogg")

    def delete_case(self, case_id: str) -> None:
        row = self.cases.get_entity("e", case_id)
        if row.get("audio"):
            self.container.delete_blob(row["audio"])
        self.cases.delete_entity("e", case_id)

    def clear(self, trace_id: str) -> None:
        self.table.get_entity(PARTITION, trace_id)
        self.table.upsert_entity(
            {
                "PartitionKey": PARTITION,
                "RowKey": trace_id,
                "flags": "",
                "flagged": False,
                "note": "",
            }
        )

    def page(
        self,
        after: str = "",
        limit: int = 50,
        where: Iterable[str] = (),
        keep: Callable[[dict[str, Any]], bool] | None = None,
    ) -> tuple[list[dict[str, Any]], str]:
        clauses = [
            f"PartitionKey eq '{PARTITION}'",
            *([f"RowKey gt '{after}'"] if after else []),
            *where,
        ]
        found: list[dict[str, Any]] = []
        last = ""
        started = time.perf_counter_ns()
        try:
            entities = self.table.query_entities(" and ".join(clauses), results_per_page=200)
            for scanned, row in enumerate(entities, 1):
                last = row["RowKey"]
                if keep is None or keep(row):
                    found.append(row)
                if len(found) == limit or scanned == SCAN_LIMIT:
                    return found, last
            return found, ""
        finally:
            record_storage_read(time.perf_counter_ns() - started)

    def since(self, day: str) -> list[dict[str, Any]]:
        bound = f"{10**13 - dates.day_start_ms(day) + 1:013d}"
        started = time.perf_counter_ns()
        try:
            return list(
                self.table.query_entities(f"PartitionKey eq '{PARTITION}' and RowKey lt '{bound}'")
            )
        finally:
            record_storage_read(time.perf_counter_ns() - started)

    def row(self, trace_id: str) -> dict[str, Any]:
        started = time.perf_counter_ns()
        try:
            return self.table.get_entity(PARTITION, trace_id)
        finally:
            record_storage_read(time.perf_counter_ns() - started)

    def children(self, trace_id: str, parent_created_utc: str = "") -> list[dict[str, Any]]:
        """Return compact summaries for child traces linked via `parent eq trace_id`."""
        if not TRACE_ID.fullmatch(trace_id or ""):
            return []
        clauses = [f"PartitionKey eq '{PARTITION}'", f"parent eq '{trace_id}'"]
        if parent_created_utc:
            try:
                parent_ms = dates.epoch_ms(datetime.fromisoformat(parent_created_utc))
            except ValueError:
                parent_ms = 0
            if parent_ms > 0:
                lo = f"{10**13 - (parent_ms + 30 * 60_000):013d}"
                hi = f"{10**13 - (parent_ms - 5_000) + 1:013d}"
                clauses.extend((f"RowKey ge '{lo}'", f"RowKey lt '{hi}'"))
        query = " and ".join(clauses)
        started = time.perf_counter_ns()
        try:
            return [
                {
                    "id": row["RowKey"],
                    "name": row.get("name", ""),
                    "source": row.get("source", ""),
                    "ms": row.get("ms", 0),
                    "usd": row.get("usd", 0.0),
                    "errors": row.get("errors", ""),
                    "created_utc": row.get("created_utc", ""),
                    "status": row.get("status", ""),
                }
                for row in self.table.query_entities(query)
            ]
        finally:
            record_storage_read(time.perf_counter_ns() - started)

    def tree(self, trace_id: str) -> dict[str, Any]:
        return json.loads(self.container.download_blob(f"{trace_id}/trace.json").readall())

    def media(self, trace_id: str, number: int | str) -> tuple[bytes, str]:
        return self._download(f"{trace_id}/{number}", "")

    def delete(self, trace_id: str) -> None:
        for name in self.container.list_blob_names(name_starts_with=f"{trace_id}/"):
            self.container.delete_blob(name)
        self.table.delete_entity(PARTITION, trace_id)
        self._outsider_day = ""
        self._outsider_count = 0

    def wipe(self) -> None:
        from azure.core.exceptions import ResourceNotFoundError

        from falousi.storage.store import delete_all_entities

        delete_all_entities(self.table)
        delete_all_entities(self.cases)
        self._outsider_day = ""
        self._outsider_count = 0
        try:
            names = list(self.container.list_blob_names())
        except ResourceNotFoundError:
            return
        for name in names:
            with contextlib.suppress(ResourceNotFoundError):
                self.container.delete_blob(name)


class _LazyContainer:
    """Defer importing and creating ContainerClient until first blob access."""

    def __init__(self, factory: Callable[[], Any]) -> None:
        self._factory = factory
        self._client: Any | None = None

    def _get(self) -> Any:
        if self._client is None:
            self._client = self._factory()
        return self._client

    def create_container(self, *args: Any, **kwargs: Any) -> Any:
        return self._get().create_container(*args, **kwargs)

    def upload_blob(self, *args: Any, **kwargs: Any) -> Any:
        return self._get().upload_blob(*args, **kwargs)

    def download_blob(self, *args: Any, **kwargs: Any) -> Any:
        return self._get().download_blob(*args, **kwargs)

    def delete_blob(self, *args: Any, **kwargs: Any) -> Any:
        return self._get().delete_blob(*args, **kwargs)

    def list_blob_names(self, *args: Any, **kwargs: Any) -> Any:
        return self._get().list_blob_names(*args, **kwargs)


def _lazy_container_from_connection(connection: str) -> _LazyContainer:
    def build() -> Any:
        from azure.storage.blob import ContainerClient

        return ContainerClient.from_connection_string(connection, CONTAINER)

    return _LazyContainer(build)


def _lazy_container_from_url(url: str, credential: Any) -> _LazyContainer:
    def build() -> Any:
        from azure.storage.blob import ContainerClient

        return ContainerClient(url, CONTAINER, credential=credential)

    return _LazyContainer(build)


def connect() -> Sink:
    """Create a Sink connected to Azurite or Azure Storage via environment config."""
    from azure.data.tables import TableClient

    connection = os.environ.get("TABLES_CONNECTION")
    if connection:
        return Sink(
            TableClient.from_connection_string(connection, TABLE),
            _lazy_container_from_connection(connection),
            TableClient.from_connection_string(connection, CASES),
        )
    from falousi.storage.tables import default_azure_credential

    url, credential = os.environ["TABLES_ACCOUNT_URL"], default_azure_credential()
    blobs = url.replace(".table.", ".blob.")
    return Sink(
        TableClient(url, TABLE, credential=credential),
        _lazy_container_from_url(blobs, credential),
        TableClient(url, CASES, credential=credential),
    )
