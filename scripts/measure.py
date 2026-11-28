"""Measure p50/p95 latencies across main web endpoints using Server-Timing headers.

Usage:
    .venv/Scripts/python.exe scripts/measure.py <base_url> [--runs N] [--password-env VAR]

Prompts for the web password (or reads --password-env), signs in via /login, and calls
home, dashboard, planner, and entries N times each (default 5). Prints durations only.
"""

import argparse
import getpass
import math
import os
import re
import sys
import time

import httpx
from common import run

ENDPOINTS = ("home", "dashboard", "planner", "entries")
SERVER_TIMING_RE = re.compile(
    r'total;dur=(\d+(?:\.\d+)?),\s*store;desc="(\d+)";dur=(\d+(?:\.\d+)?)'
)


def percentile(values, p):
    """Nearest-rank percentile for non-empty sequence of numbers."""
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, math.ceil((p / 100) * len(ordered)) - 1))
    return ordered[index]


def parse_server_timing(header):
    """Extract (total_ms, store_reads, store_ms) from Server-Timing header, or None."""
    match = SERVER_TIMING_RE.search(header or "")
    if not match:
        return None
    return float(match.group(1)), int(match.group(2)), float(match.group(3))


def login(client, base_url, password):
    response = client.post(
        f"{base_url}/login",
        data={"password": password},
        headers={"Origin": base_url},
        follow_redirects=False,
    )
    if response.status_code != 303:
        raise SystemExit(f"Login failed with status {response.status_code}.")
    # Over plain http:// (local `func start`), httpx drops the Secure cookie from its jar;
    # forward the session pair explicitly so local benchmarking works without weakening Secure.
    raw = response.headers.get("set-cookie", "")
    cookie_pair = raw.split(";", 1)[0].strip()
    if cookie_pair and base_url.startswith("http://"):
        client.headers["Cookie"] = cookie_pair


def measure_endpoints(client, base_url, runs):
    results = {}
    for endpoint in ENDPOINTS:
        samples = []
        for _ in range(runs):
            started = time.perf_counter_ns()
            response = client.get(f"{base_url}/api/{endpoint}")
            wall_ms = (time.perf_counter_ns() - started) / 1_000_000
            if response.status_code != 200:
                raise SystemExit(f"GET /api/{endpoint} failed with status {response.status_code}.")
            timing = parse_server_timing(response.headers.get("Server-Timing", ""))
            samples.append(
                {
                    "wall_ms": wall_ms,
                    "total_ms": timing[0] if timing else None,
                    "reads": timing[1] if timing else None,
                    "store_ms": timing[2] if timing else None,
                }
            )
        results[endpoint] = samples
    return results


def main():
    parser = argparse.ArgumentParser(description="Measure endpoint latency and Server-Timing")
    parser.add_argument("base_url", help="Base URL of the web app, e.g. http://127.0.0.1:7071")
    parser.add_argument("--runs", type=int, default=5, help="Requests per endpoint (default: 5)")
    parser.add_argument("--password-env", default="", help="Optional env var name holding password")
    args = parser.parse_args()

    base_url = args.base_url.rstrip("/")
    password = (
        os.environ[args.password_env] if args.password_env else getpass.getpass("Web password: ")
    )
    if not password:
        raise SystemExit("Empty password.")

    with httpx.Client(timeout=60) as client:
        login(client, base_url, password)
        results = measure_endpoints(client, base_url, args.runs)

    print("Endpoint    Wall p50   Wall p95   Srv p50    Srv p95    Store p50  Reads")
    for endpoint, samples in results.items():
        walls = [s["wall_ms"] for s in samples]
        totals = [s["total_ms"] for s in samples if s["total_ms"] is not None]
        stores = [s["store_ms"] for s in samples if s["store_ms"] is not None]
        reads = [s["reads"] for s in samples if s["reads"] is not None]
        srv_p50 = f"{percentile(totals, 50):7.1f}" if totals else "      -"
        srv_p95 = f"{percentile(totals, 95):7.1f}" if totals else "      -"
        sto_p50 = f"{percentile(stores, 50):7.1f}" if stores else "      -"
        rds = f"{max(reads)}" if reads else "-"
        print(
            f"{endpoint:<10}  {percentile(walls, 50):7.1f}ms  {percentile(walls, 95):7.1f}ms  "
            f"{srv_p50}ms  {srv_p95}ms  {sto_p50}ms  {rds}"
        )


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    run(main)
