# Load Smoke Test Results (Phase 14)

- **Date:** 2026-12-25
- **Script:** `scripts/load_test.py`
- **Target:** local Uvicorn single process on Windows, `127.0.0.1:8010`, SQLite
  (`tmp/dev.db`, migrated with Alembic)
- **Mix:** round-robin `GET /healthz`, `GET /api/v1/projects`,
  `GET /api/v1/runs?limit=10` (with bearer auth)
- **Load:** 90 requests, concurrency 10

## Result

| Metric | Value |
| --- | --- |
| Requests | 90 |
| Errors | 0 |
| Wall time | 1.594 s |
| Throughput | 56.5 req/s |

| Endpoint | Count | Avg | p50 | p95 | Max |
| --- | --- | --- | --- | --- | --- |
| `/healthz` | 30 | 154.57 ms | 112.34 ms | 372.49 ms | 487.57 ms |
| `/api/v1/projects` | 30 | 146.99 ms | 139.28 ms | 268.47 ms | 304.36 ms |
| `/api/v1/runs?limit=10` | 30 | 146.52 ms | 133.06 ms | 275.15 ms | 305.75 ms |

Raw output: `docs/LOAD_TEST_RESULTS.json`.

## Notes

- This measures only light read/health endpoints on a laptop with SQLite; it is a
  smoke check, not a capacity plan. Sandbox execution, LLM calls and verification
  are dominated by Docker/Ollama/provider latency (seconds, not milliseconds) and
  are deliberately not part of the HTTP read load number.
- On PostgreSQL, connection pooling and multiple workers should be re-measured on
  the actual deployment host before quoting production capacity.
- First attempt with a fresh SQLite database failed 45/90 requests because
  historical Alembic migrations used PostgreSQL-only `now()` defaults; migrations
  were fixed to `sa.func.now()` for cross-database compatibility and the run above
  is the clean re-run after the fix (0 errors).
