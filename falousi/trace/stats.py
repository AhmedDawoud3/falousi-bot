"""Trace dashboard aggregation, HTTP body/header decoding, and graph helpers."""

from __future__ import annotations

import contextlib
import json
import math
from collections import defaultdict
from collections.abc import Generator, Mapping
from datetime import date, datetime, timedelta
from typing import Any

from falousi.domain.dates import local_date
from falousi.trace.models import KEPT_HEADERS, SOURCES, TEXT_TYPES


def _walk(span: dict[str, Any]) -> Generator[dict[str, Any]]:
    yield span
    for child in span.get("children", []):
        yield from _walk(child)


def percentile(values: list[int], share: float) -> int:
    """Nearest rank percentile."""
    ordered = sorted(values)
    return ordered[max(0, math.ceil(share * len(ordered)) - 1)]


def stats(rows: list[dict[str, Any]], today: date, days: int) -> dict[str, Any]:
    """Dashboard metrics per Cairo day over `days` ending at `today`."""
    names = [(today - timedelta(days=back)).isoformat() for back in range(days - 1, -1, -1)]
    volume: dict[str, dict[str, int]] = {
        day: dict.fromkeys((*SOURCES, "outsider"), 0) for day in names
    }
    day_cost: dict[str, dict[str, float]] = {day: defaultdict(float) for day in names}
    quality: dict[str, dict[str, int]] = {
        day: dict.fromkeys(("traces", "errors", "unknown", "corrected", "bad"), 0) for day in names
    }
    times: dict[str, list[int]] = defaultdict(list)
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
        counts["errors"] += int(row.get("status") == "error")
        for name in ("unknown", "corrected", "bad"):
            counts[name] += int(name in row.get("flags", "").split(","))
        steps = json.loads(row.get("stepstats") or "{}")
        for name, (ms, usd) in steps.items():
            times[name].append(ms)
            day_cost[day][name] += usd
        other = row.get("usd", 0) - sum(usd for _, usd in steps.values())
        if other > 1e-9:
            day_cost[day]["other"] += other
        times[f"request · {row['source']}"].append(row.get("ms", 0))
    return {
        "days": names,
        "volume": [{"day": day} | volume[day] for day in names],
        "cost": [
            {"day": day, "total": round(sum(day_cost[day].values()), 6)}
            | {k: round(v, 6) for k, v in day_cost[day].items()}
            for day in names
        ],
        "quality": [{"day": day} | quality[day] for day in names],
        "speed": sorted(
            (
                {
                    "step": name,
                    "count": len(ms),
                    "p50": percentile(ms, 0.5),
                    "p95": percentile(ms, 0.95),
                }
                for name, ms in times.items()
            ),
            key=lambda item: -int(item["p95"]),
        ),
    }


def body(content_type: str | None, data: bytes | bytearray | None) -> Any:
    """Decode text/JSON trace bodies; summarize binary bodies by length."""
    if not data:
        return None
    ctype = (content_type or "").lower()
    if ctype.startswith("application/json"):
        with contextlib.suppress(ValueError):
            return json.loads(data)
    if ctype.startswith(TEXT_TYPES):
        return data.decode("utf-8", errors="replace")
    return {"type": ctype, "bytes": len(data)}


def headers(given: Mapping[str, str]) -> dict[str, str]:
    """Keep allowlisted HTTP headers for trace storage."""
    return {name.lower(): value for name, value in given.items() if name.lower() in KEPT_HEADERS}


def graph_topology(compiled: Any) -> dict[str, Any]:
    """Extract serializable LangGraph nodes and edges for TraceGraphView."""
    drawable = compiled.get_graph()
    nodes = [
        {
            "id": nid,
            "label": nid.replace("_", " ").title(),
            "type": "boundary" if nid in ("__start__", "__end__") else "node",
        }
        for nid in drawable.nodes
    ]
    edges = [
        {
            "source": edge.source,
            "target": edge.target,
            "conditional": bool(getattr(edge, "conditional", False)),
            "label": str(getattr(edge, "data", "") or ""),
        }
        for edge in drawable.edges
    ]
    return {"nodes": nodes, "edges": edges}
