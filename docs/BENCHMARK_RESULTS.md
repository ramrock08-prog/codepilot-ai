# CodePilot AI Benchmark Results (Phase 9)

- **Date:** 2026-12-25
- **Harness:** `codepilot_ai/evaluation/benchmark.py` + `scripts/run_benchmark.py`
- **Dataset:** QuixBugs v0 Python repair subset (10 tasks: bitcount, bucketsort,
  find_first_in_sorted, find_in_sorted, flatten, gcd, get_factors, hanoi,
  is_valid_parenthesization, kheapsort), one-line defects with official test cases
- **Task:** given the buggy program, return the complete fixed program through the
  Model Gateway (`repair` profile, Pydantic `RepairOutput` schema, bounded
  validation retry = 1, temperature 0). A task is **solved** only when every
  QuixBugs test case passes against the returned program.

## Measured results

| Provider / model | Tasks | Schema valid | First-pass valid | Solved | Avg latency | p50 latency | Raw file |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Gemini `gemini-3.5-flash-lite` (external, OpenAI-compatible) | 10 | **10/10 (100%)** | **10/10** | **7/10 (70%)** | 3,428.5 ms | 3,381 ms | `results/gemini_gemini-3.5-flash-lite_20261224T190219Z.json` |
| Ollama `llama3.2:latest` (local, default) | 10 | 9/10 (90%) | 4/10 | 3/10 (30%) | 45,253.4 ms | 68,027 ms | `results/ollama_llama3.2-latest_20261224T185405Z.json` |
| Groq `llama-3.3-70b-versatile` | — | not measured | — | — | — | — | API key expired (`invalid_api_key`, HTTP 401/403) |
| Ollama `qwen2.5-coder:3b` | — | not benchmarked | — | — | — | — | Pilot prompt returned prose/markdown instead of schema-valid JSON, 74.3 s, failed correctness vs `llama3.2` 26.7 s valid in the same pilot; not promoted |

Per-task outcome (Gemini): solved `bitcount`, `bucketsort`, `find_first_in_sorted`,
`find_in_sorted`, `gcd`, `get_factors`, `is_valid_parenthesization`; wrong
`flatten`, `hanoi`, `kheapsort`.
Per-task outcome (llama3.2): solved `bitcount`, `gcd`, `get_factors`; wrong
`bucketsort`, `find_first_in_sorted`, `find_in_sorted`, `hanoi`,
`is_valid_parenthesization`, `kheapsort`; schema-invalid `flatten`.

## Interpretation and provider decision

- **Local default stays Ollama `llama3.2:latest`.** It runs offline, costs $0,
  and returns valid JSON on 9/10 tasks, but repair accuracy is modest (30%) and
  latency is high (~45 s average) on this 4 GB VRAM / CPU-fallback laptop.
- **Gemini `gemini-3.5-flash-lite` is clearly the strongest measured provider**
  (100% schema validity, 70% solved, ~3.4 s average). It is therefore configured
  as the external provider for the public Render deployment (tenant policy
  `external_allowed`, allowlist `gemini`).
- **Groq** would be evaluated with the same command once a valid key is available.
  Its adapter shares the OpenAI-compatible implementation with Gemini, including
  `json_schema` structured-output enforcement with a fallback to `json_object`.
- **Qwen2.5-Coder 3B** was pulled for evaluation but was slower and less reliable
  at structured output on this machine; it is not the default.

## Reproduce

```bash
# Local Ollama
python scripts/run_benchmark.py --provider ollama --model llama3.2:latest --limit 10

# Gemini (external; key via env, never committed)
CODEPILOT_GEMINI_API_KEY="<your-key>" python scripts/run_benchmark.py --provider gemini --model gemini-3.5-flash-lite --limit 10

# Groq (when a valid key is available)
CODEPILOT_GROQ_API_KEY="<your-key>" python scripts/run_benchmark.py --provider groq --model llama-3.3-70b-versatile --limit 10
```

On Windows PowerShell set the key first with
`$env:CODEPILOT_GEMINI_API_KEY = "<your-key>"` (or `CODEPILOT_GROQ_API_KEY`) and
run the same `python scripts/run_benchmark.py ...` command.

## Harness notes and limitations

- Benchmark code is executed in an isolated Python subprocess (`-I`) with a
  5 second per-task timeout and a clean temporary working directory, not the
  hardened Docker sandbox (for throughput on the development laptop). This is
  acceptable for local evaluation of model output and is not used to serve users.
- Only 10 of the 40 QuixBugs programs were measured in this run. `--limit 40`
  runs the full set.
- `schema_valid` counts tasks where the gateway obtained a validated response
  within the bounded repair retries; `first_pass_valid` counts tasks valid on the
  first attempt.
- Latency includes model call(s) + validation, measured on a laptop with an
  RTX 2050 4 GB GPU and Ollama local inference; cloud latency varies with network.
- QuixBugs is a single-line-defect benchmark. These numbers say nothing about
  multi-file repository repairs or the quality of the full RCA workflow.
