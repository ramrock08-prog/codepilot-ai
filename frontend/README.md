# CodePilot AI — Frontend (Phase 11)

React 19 + Vite single-page dashboard for the CodePilot AI backend. Plain JSX, no UI
framework; custom CSS in `src/styles.css` (dark developer-tool theme).

## Requirements

- Node.js 20.19+ (or 22.12+) and npm — on this machine Node lives at `F:\Tools\nodejs`.
- The CodePilot AI backend running on `http://127.0.0.1:8000` (for `npm run dev`, Vite
  proxies `/api` to it).

## Run in development

```powershell
cd F:\codepilot-ai\frontend
$env:Path = "F:\Tools\nodejs;$env:Path"
& F:\Tools\nodejs\npm.cmd install
& F:\Tools\nodejs\npm.cmd run dev
```

Open the printed URL (usually `http://localhost:5173`). Requests to `/api/...` are
proxied to `http://127.0.0.1:8000` (see `vite.config.js`).

## Lint and production build

```powershell
cd F:\codepilot-ai\frontend
& F:\Tools\nodejs\npm.cmd run lint
& F:\Tools\nodejs\npm.cmd run build
```

`npm run build` writes the static bundle to `frontend/dist/`, which the FastAPI backend
serves in production. `npm run preview` serves that build locally (it does not proxy
`/api`, so use `npm run dev` or the FastAPI server for API calls).

## What the app does

- **Sidebar** — brand, "New run", recent runs (goal, status pill, created time), AI status
  summary and Settings. Collapses into an off-canvas drawer behind a top bar on mobile.
- **New Run** — project selector (from `GET /projects`), goal input, monospace source and
  test editors prefilled with the demo `gcd` bug. "Create run & execute" calls
  `POST /runs` (with an `Idempotency-Key`) and then `POST /runs/{id}/sandbox-execute`
  with the editor content, then opens the run workspace.
- **Run workspace** — header (goal, status, stage, version, run ID, created time),
  editable source/tests editors and a toolbar. **Auto-fix & verify** is the primary action:
  it calls `POST /runs/{id}/solve` with `{ "max_attempts": 2 }` to let the backend propose,
  test and retry patches in one click. It is enabled only when the run has tests
  (`run.test_code`) or the tests editor contains test code; otherwise it is disabled with an
  "Add tests to enable verified auto-fix" tooltip and an inline hint. When it finishes, the
  latest attempt's patch and verification are shown immediately and a notice reports
  "Patch verified on attempt N" or "Auto-fix finished without a verified patch — see
  verification details". The other toolbar actions are Run code, Analyze with AI, Propose
  patch, Generate tests, Review patch, Verify patch and Security scan. Each action shows its
  own spinner and locks the toolbar while running.
  - After a patch exists, **Use patched code** copies `content.patched_code` into the
    source editor (available in the editor bar and the patch panel).
  - After tests exist, **Use generated tests** copies `content.tests` into the tests
    editor.
- **Result panels** (latest artifact of each kind, only shown when populated):
  execution, root cause, patch proposal with colored unified diff, generated tests, patch
  review, verification (verdict + L0–L4 checks), security scan findings, activity
  timeline and model telemetry (`GET /models/calls?limit=25`).
- **Settings drawer** — API key (stored in `localStorage` under `codepilot.apiKey`,
  default `dev-api-key`), AI policy toggle (`local_only` / `external_allowed`) with an
  allowed-providers allowlist (`PATCH /orgs/me/ai-policy`), and a live model/sandbox
  status panel (`GET /models/status`).
- **Per-run state** is cached in memory: switching runs reloads the run, artifacts and
  events from the API and keeps unsaved editor drafts for each run. Errors from any
  request surface in a dismissible banner without breaking the rest of the page.

## Action payload assumptions

- **Run code** sends `{ code, test_code, timeout: 20 }` from the editors to
  `POST /runs/{id}/sandbox-execute`.
- **Verify patch** sends `patched_code` = current source editor content when the editor
  differs from the run's original `source_code` (or when no patch artifact exists); if
  the editor still holds the original code and a patch artifact exists, `patched_code`
  is omitted so the backend verifies its latest patch artifact. `test_code` is sent only
  when the editor differs from the run's stored tests. `generated_tests` is omitted so
  the backend uses its latest `tests` artifact for L3.
- **Security scan** sends `{ code }` when the editor differs from the run's original
  source (or no patch exists); otherwise `{}` so the backend scans its latest patch
  artifact (falling back to the original source).
- **Review** sends `{}`; the backend reviews its latest patch artifact.
- **Auto-fix & verify** sends `{ "max_attempts": 2 }` to `POST /runs/{id}/solve`. The
  displayed patch and verification panels are set from the last attempt's `patch.content`
  and `verification` in the response (the verification content also carries the patch diff
  and patched code when present), then the run, artifacts, events and model calls are
  refetched so the persisted artifacts take over. A 400 (e.g. the run has no stored
  `test_code`), 403, 429 or 503 error is shown in the error banner with its `detail`.
- **Analyze / Propose patch / Generate tests** send no body.
- After any AI action, the run, artifacts, events and model calls are refetched. A
  failed AI call also triggers a telemetry refresh because the backend may still record
  the attempted call.

## File map

```
frontend/
  package.json          scripts: dev, build, lint, preview
  vite.config.js        React plugin + /api dev proxy -> http://127.0.0.1:8000
  eslint.config.js      @eslint/js + react-hooks recommended + react-refresh
  index.html            entry HTML (serves /src/main.jsx, /favicon.svg)
  public/favicon.svg
  src/
    main.jsx            React root
    App.jsx             state, data loading, action handlers, layout
    api.js              fetch wrapper, API key storage, ApiError
    utils.js            formatters, status tones, artifact selectors, demo code, payload builders
    styles.css          full dark theme + responsive rules
    components/
      Sidebar.jsx       brand, new run, recent runs, AI status, settings button
      NewRunView.jsx    project + goal + editors + create/submit flow
      RunWorkspace.jsx  run header, editors, toolbar, results, activity/telemetry
      SettingsDrawer.jsx API key, AI policy, model & sandbox status
      panels.jsx        execution, RCA, patch, tests, review, verification, security, events, telemetry
      CodeEditor.jsx    monospace editor with line-number gutter
      Icon.jsx          inline SVG icon set
      Spinner.jsx
  dist/                 generated by `npm run build` (git-ignored)
```

## Notes

- The API base path is `/api/v1` (same origin). The API key is sent as
  `Authorization: Bearer <key>` on every request.
- Errors returned as `{ "detail": "..." }` (including FastAPI 422 validation lists) are
  shown verbatim in the error banner.
- Saving a new API key stores it immediately and reloads projects, runs, model status,
  policy and telemetry for the new key.
