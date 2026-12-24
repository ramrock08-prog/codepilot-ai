"""Small HTTP load smoke test for Phase 14 performance checks.

Example:
  python scripts/load_test.py --base-url http://127.0.0.1:8000 --requests 60 --concurrency 10
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import time
from pathlib import Path

import httpx


async def run_load(base_url: str, api_key: str, requests: int, concurrency: int) -> dict:
    headers = {"Authorization": f"Bearer {api_key}"}
    paths = [
        ("/healthz", {}),
        ("/api/v1/projects", headers),
        ("/api/v1/runs?limit=10", headers),
    ]
    latencies: dict[str, list[float]] = {path: [] for path, _ in paths}
    errors = 0
    semaphore = asyncio.Semaphore(concurrency)

    async with httpx.AsyncClient(base_url=base_url, timeout=30.0) as client:
        async def one(path: str, request_headers: dict[str, str]) -> None:
            nonlocal errors
            async with semaphore:
                started = time.perf_counter()
                try:
                    response = await client.get(path, headers=request_headers)
                    elapsed_ms = (time.perf_counter() - started) * 1000
                    latencies[path].append(elapsed_ms)
                    if response.status_code >= 400:
                        errors += 1
                except httpx.HTTPError:
                    errors += 1

        jobs = []
        for index in range(requests):
            path, request_headers = paths[index % len(paths)]
            jobs.append(one(path, request_headers))
        wall_start = time.perf_counter()
        await asyncio.gather(*jobs)
        wall_seconds = time.perf_counter() - wall_start

    summary: dict[str, object] = {
        "base_url": base_url,
        "requests": requests,
        "concurrency": concurrency,
        "errors": errors,
        "wall_seconds": round(wall_seconds, 3),
        "requests_per_second": round(requests / wall_seconds, 1) if wall_seconds else 0,
        "endpoints": {},
    }
    for path, samples in latencies.items():
        if not samples:
            continue
        ordered = sorted(samples)
        p95_index = min(len(ordered) - 1, int(len(ordered) * 0.95))
        summary["endpoints"][path] = {  # type: ignore[index]
            "count": len(samples),
            "avg_ms": round(statistics.mean(samples), 2),
            "p50_ms": round(ordered[len(ordered) // 2], 2),
            "p95_ms": round(ordered[p95_index], 2),
            "max_ms": round(ordered[-1], 2),
        }
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="CodePilot AI load smoke test")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--api-key", default="dev-api-key")
    parser.add_argument("--requests", type=int, default=60)
    parser.add_argument("--concurrency", type=int, default=10)
    parser.add_argument("--output", default=None)
    args = parser.parse_args()
    summary = asyncio.run(
        run_load(args.base_url, args.api_key, args.requests, args.concurrency)
    )
    print(json.dumps(summary, indent=2))
    if args.output:
        Path(args.output).write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return 0 if summary["errors"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
