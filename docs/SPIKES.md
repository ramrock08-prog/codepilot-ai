# Phase 1 Validation Spikes

- **Date:** 2026-12-18
- **Purpose:** test the riskiest Phase 1 assumptions with throwaway code before implementation begins.
- **Status:** Complete - results below; no product code was written.
- **Related:** [ADR-003](adr/0003-sandbox-isolation-tiers.md), [ADR-004](adr/0004-model-gateway-and-provider-abstraction.md), [ADR-005](adr/0005-evidence-and-verification-model.md), [Development Log](DEVELOPMENT_LOG.md)

> Raw spike scripts and outputs live in the git-ignored folder `tmp/phase1-spikes/`. They are deliberately not committed.

## Environment

| Item | Value |
|---|---|
| OS | Windows, PowerShell 5.1; WSL2 Ubuntu 24.04 available |
| Python for spikes | CPython 3.12.13, managed by `uv` (installed under `F:\uv\python`) |
| Virtual environment | `F:\codepilot-ai\tmp\phase1-spikes\.venv` |
| Tree-sitter | `tree-sitter` 0.27.0, `tree-sitter-python` 0.25.0 |
| Ruff | 0.17.8 |
| Ollama | 0.40.22 |
| Model | `llama3.2:latest` (2.0 GB, general-purpose placeholder) |
| GPU | NVIDIA RTX 2050, 4 GB VRAM (whether Ollama used GPU or CPU was not instrumented) |

## Fixture

Four small Python files under `tmp/phase1-spikes/sample/`:

- `app/calc.py` - dataclass `Calculator` with `add`/`divide` methods and a `multiply` function.
- `app/issues.py` - unused imports (`os`, `sys`) and an undefined name (`undefined_name`).
- `app/broken.py` - deliberate syntax error: `def broken(:`.
- `tests/test_calc.py` - three test functions using pytest.

This is a smoke-test fixture, not a benchmark.

## Spike 1 - Tree-sitter parsing

**Command:** `python tree_sitter_spike.py sample`

**Result:** all four files parsed in **4.28 ms** total.

| File | Functions found | Classes | Imports | `has_error` |
|---|---|---|---|---|
| `app/calc.py` | `add`, `divide`, `multiply` | `Calculator` | 1 | false |
| `app/issues.py` | `broken` | 0 | 2 | false |
| `app/broken.py` | `broken` (line 1) | 0 | 0 | **true** - missing `)` at line 1, column 11 |
| `tests/test_calc.py` | 3 test functions | 0 | 2 | false |

**What this validates:**

- Tree-sitter produces concrete syntax trees with byte offsets and line/column positions suitable for code locations.
- Error tolerance works: the syntactically invalid file still yields a tree and a partial symbol list instead of crashing the indexer.

**Limitations and follow-ups:**

- The spike is syntax-only. It does **not** resolve names, types, imports or call targets; that needs `ast` plus a semantic tool (Pyright/Jedi) as planned.
- Methods appear as `function_definition` nodes nested inside `class_definition`. The real symbol builder must attach parents and compute qualified names; the spike did not.
- Nodes were collected with a stack, so output order was not source order. The real indexer must sort by position for deterministic results.
- 4.28 ms on four tiny files says nothing about large-repository performance. Measure real repositories in Phase 4.
- `tree_sitter_python` has no `__version__` attribute in 0.25.0; use `importlib.metadata.version("tree-sitter-python")`.

## Spike 2 - Ruff to SARIF

**Command:** `ruff check --output-format sarif --output-file ruff.sarif sample`

Ruff exited with code 1 because findings were present (expected; exit code 2 would indicate a tool error).

**Result:** valid SARIF **2.1.0**, tool `ruff` 0.17.8, **6 results**:

| ruleId | Level | File (URI) | Line | Message |
|---|---|---|---|---|
| `invalid-syntax` | error | `file:///F:/.../sample/app/broken.py` | 1 | Expected a parameter or the end of the parameter list |
| `invalid-syntax` | error | `file:///F:/.../sample/app/broken.py` | 1 | Expected `)`, found newline |
| `F401` | error | `file:///F:/.../sample/app/issues.py` | 1 | `os` imported but unused |
| `F401` | error | `file:///F:/.../sample/app/issues.py` | 2 | `sys` imported but unused |
| `F821` | error | `file:///F:/.../sample/app/issues.py` | 6 | Undefined name `undefined_name` |
| `I001` | error | `file:///F:/.../sample/tests/test_calc.py` | 1 | Import block is un-sorted or un-formatted |

**What this validates:**

- SARIF is machine-readable and carries the rule, level, location and message needed to create findings.
- A syntax error is reported twice by Ruff (two diagnostics for one file), so deduplication or distinct fingerprints are required.

**Normalisation requirements discovered:**

- `artifactLocation.uri` is an **absolute `file:///F:/...` URI**, not a repository-relative path. The normaliser must strip the snapshot root, convert to POSIX relative paths, percent-decode, and reject locations outside the snapshot.
- Tool version must be recorded with findings so cached results can be invalidated when tools change.
- `helpUri` can be `null`; rule metadata may be incomplete.
- Exit code 1 means "findings found" and must not be treated as a tool failure; non-zero handling needs an adapter contract.
- SARIF is an **input format**, not the domain model. Findings, evidence and locations are mapped into the ADR-005 schema.

## Spike 3 - Ollama structured output

**Setup:** Ollama `0.40.22` at `http://127.0.0.1:11434`, model `llama3.2:latest`, `format` set to a JSON Schema, `temperature: 0`, `seed: 42`, `num_predict: 256`, `stream: false`.

**Schema fields required:** `finding_id`, `root_cause`, `evidence_ids` (array of enum `E1`/`E2`), `confidence` (enum `high`/`medium`/`low`), no additional properties.

**Prompt:** a synthetic RCA task asking for `finding_id = "F-001"`, a root cause using evidence `E1` (the `divide` method) and `E2` (a failing `test_divide_by_zero` with `ZeroDivisionError`), and only listed evidence IDs. This is a schema-compliance test, not an evaluation of debugging ability.

**Result: 3 of 3 responses schema-valid (100%).**

| Trial | Valid | Latency | Prompt tokens | Output tokens | Notes |
|---|---|---|---|---|---|
| 1 | yes | 12,128.2 ms | 204 | 49 | Cold first call |
| 2 | yes | 1,433.6 ms | 204 | 49 | Warm |
| 3 | yes | 1,402.4 ms | 204 | 49 | Warm |

All three returned identical content:

```json
{
  "finding_id": "F-001",
  "root_cause": "Division by zero in the divide method",
  "evidence_ids": ["E1", "E2"],
  "confidence": "high"
}
```

**What this validates:**

- Ollama's JSON-schema `format` worked with the installed version and model for this small schema.
- Schema-constrained decoding removes most syntax errors; validation is still required for semantics and evidence references.

**Limitations - do not over-read this result:**

- One tiny, simple schema, one synthetic task, three trials, one general-purpose 2 GB model.
- The model's `confidence: "high"` is self-reported; ADR-005 explicitly does not treat it as calibrated truth.
- No repair-retry path, fallback provider, invalid-output case or cost calculation was exercised.
- No code-reasoning or patch-generation quality was measured. Candidate 3B-7B code-specialised models must be evaluated on the benchmark before any model becomes a default.
- Whether inference used the GPU was not instrumented; a cold start of about 12 s and warm calls of about 1.4 s are observed client-side latencies, not a benchmark.

## Decisions affected

| Assumption | Status after spikes |
|---|---|
| Tree-sitter is a viable incremental syntax layer with error tolerance | **Supported** for syntax; semantic resolution still needs separate tools |
| Ruff can emit SARIF suitable for normalisation | **Supported**; absolute URI handling and duplicate diagnostics are required normaliser behaviour |
| Ollama can return schema-valid structured output on this machine | **Supported for a small schema**; broad reliability and code quality remain unproven |
| Local model is ready to be the default repair model | **Not yet** - evaluation harness and candidate models required |

No ADR is contradicted. ADR-004's structured-output plumbing assumption is partly validated; ADR-003's Tier 1 (gVisor) remains untested and is explicitly deferred to Phase 12 on a dedicated Linux host.

## Follow-ups

1. Add SARIF normaliser tests covering absolute URIs, percent-encoding, path traversal rejection, duplicate syntax diagnostics and exit codes 0/1/2.
2. In the indexer, attach parents, compute qualified names, and sort symbols by source position.
3. Build the evaluation harness and benchmark dataset v0 before Phase 7-8; include multiple schemas, more trials and at least one code-specialised local model candidate.
4. Measure real-repository indexing time, memory and incremental behaviour in Phase 4.
5. Validate Tier 1 isolation on the dedicated runner host in Phase 12; do not expose multi-tenant execution before that.