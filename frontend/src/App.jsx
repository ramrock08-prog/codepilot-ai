import { useCallback, useEffect, useState } from "react";
import NewRunView from "./components/NewRunView.jsx";
import RunWorkspace from "./components/RunWorkspace.jsx";
import SettingsDrawer from "./components/SettingsDrawer.jsx";
import Sidebar from "./components/Sidebar.jsx";
import Icon from "./components/Icon.jsx";
import { api, errorMessage, getApiKey, setApiKey as persistApiKey } from "./api.js";
import { buildSecurityPayload, buildVerifyPayload, latestArtifact } from "./utils.js";

const AI_ACTIONS = new Set(["analyze", "propose-patch", "generate-tests", "review", "solve"]);
// AI actions read the saved run source/tests, so sync editor edits first.
const EDITOR_SYNC_ACTIONS = new Set(["analyze", "propose-patch", "generate-tests", "review", "solve"]);

const ACTION_ERROR_TITLES = {
  solve: "Auto-fix failed",
  execute: "Run code failed",
  analyze: "Root cause analysis failed",
  "propose-patch": "Patch proposal failed",
  "generate-tests": "Test generation failed",
  review: "Patch review failed",
  verify: "Verification failed",
  "security-scan": "Security scan failed",
};

function createRunState() {
  return {
    run: null,
    sourceCode: "",
    testCode: "",
    initialized: false,
    artifacts: [],
    events: [],
    execution: null,
    loaded: false,
    loading: false,
    loadError: null,
    artifactsError: null,
    eventsError: null,
  };
}

function createPolicyState(overrides = {}) {
  return {
    loading: true,
    error: null,
    loaded: false,
    ai_policy: "local_only",
    allowed_providers: [],
    saving: false,
    ...overrides,
  };
}

function NoticeToast({ notice, onDismiss }) {
  const kind = notice.kind || "info";
  const iconName = kind === "error" ? "alert-circle" : kind === "success" ? "check" : "info";
  return (
    <div className={`notice notice--${kind}`} role={kind === "error" ? "alert" : "status"}>
      <span className="notice__icon" aria-hidden="true">
        <Icon name={iconName} size={17} />
      </span>
      <div className="notice__body">
        {notice.title ? <strong className="notice__title">{notice.title}</strong> : null}
        <p className="notice__message">{notice.message}</p>
      </div>
      <button
        type="button"
        className="icon-btn notice__close"
        onClick={onDismiss}
        aria-label="Dismiss notification"
      >
        <Icon name="x" size={15} />
      </button>
    </div>
  );
}

export default function App() {
  const [apiKey, setApiKeyState] = useState(() => getApiKey());
  const [view, setView] = useState("new");
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [notice, setNotice] = useState(null);
  const [reloadToken, setReloadToken] = useState(0);

  const [projects, setProjects] = useState([]);
  const [projectsState, setProjectsState] = useState({ loading: true, error: null });
  const [newRunProjectId, setNewRunProjectId] = useState("");
  const [runs, setRuns] = useState([]);
  const [runsState, setRunsState] = useState({ loading: true, error: null });

  const [currentRunId, setCurrentRunId] = useState(null);
  const [runLoadNonce, setRunLoadNonce] = useState(0);
  const [runStates, setRunStates] = useState({});
  const [actionStates, setActionStates] = useState({});

  const [calls, setCalls] = useState([]);
  const [callsState, setCallsState] = useState({ loading: true, error: null });

  const [modelStatus, setModelStatus] = useState({ loading: true, error: null, data: null });
  const [policy, setPolicy] = useState(() => createPolicyState());

  /* ------------------------------------------------------------ bootstrap */
  // Loads everything scoped to the current API key. Re-runs when the key is
  // saved or when the user explicitly retries. State is only set after awaits.
  useEffect(() => {
    let cancelled = false;

    async function loadProjects() {
      try {
        const data = await api.listProjects();
        if (cancelled) return;
        const list = Array.isArray(data) ? data : [];
        setProjects(list);
        setProjectsState({ loading: false, error: null });
        setNewRunProjectId((previous) =>
          list.some((project) => project.id === previous) ? previous : (list[0]?.id ?? ""),
        );
      } catch (error) {
        if (cancelled) return;
        setProjectsState({ loading: false, error: errorMessage(error) });
      }
    }

    async function loadRuns() {
      try {
        const data = await api.listRuns(50);
        if (cancelled) return;
        setRuns(Array.isArray(data) ? data : []);
        setRunsState({ loading: false, error: null });
      } catch (error) {
        if (cancelled) return;
        setRunsState({ loading: false, error: errorMessage(error) });
      }
    }

    async function loadModelStatus() {
      try {
        const data = await api.getModelsStatus();
        if (cancelled) return;
        setModelStatus({ loading: false, error: null, data: data || null });
      } catch (error) {
        if (cancelled) return;
        setModelStatus({ loading: false, error: errorMessage(error), data: null });
      }
    }

    async function loadPolicy() {
      try {
        const data = await api.getAiPolicy();
        if (cancelled) return;
        setPolicy(
          createPolicyState({
            loading: false,
            loaded: true,
            ai_policy: data?.ai_policy || "local_only",
            allowed_providers: Array.isArray(data?.allowed_providers) ? data.allowed_providers : [],
          }),
        );
      } catch (error) {
        if (cancelled) return;
        setPolicy((previous) => ({
          ...previous,
          loading: false,
          loaded: false,
          saving: false,
          error: errorMessage(error),
        }));
      }
    }

    async function loadCalls() {
      try {
        const data = await api.listModelCalls(25);
        if (cancelled) return;
        setCalls(Array.isArray(data) ? data : []);
        setCallsState({ loading: false, error: null });
      } catch (error) {
        if (cancelled) return;
        setCallsState({ loading: false, error: errorMessage(error) });
      }
    }

    loadProjects();
    loadRuns();
    loadModelStatus();
    loadPolicy();
    loadCalls();

    return () => {
      cancelled = true;
    };
  }, [reloadToken]);

  /* ------------------------------------------- load selected run's data */
  useEffect(() => {
    if (!currentRunId) return undefined;
    let cancelled = false;
    const runId = currentRunId;

    async function loadRun() {
      const [runResult, artifactsResult, eventsResult] = await Promise.allSettled([
        api.getRun(runId),
        api.listArtifacts(runId),
        api.listEvents(runId),
      ]);
      if (cancelled) return;

      const run = runResult.status === "fulfilled" ? runResult.value : null;
      const artifacts =
        artifactsResult.status === "fulfilled" && Array.isArray(artifactsResult.value)
          ? artifactsResult.value
          : null;
      const events =
        eventsResult.status === "fulfilled" && Array.isArray(eventsResult.value)
          ? eventsResult.value
          : null;
      const loadError = runResult.status === "rejected" ? errorMessage(runResult.reason) : null;
      const artifactsError =
        artifactsResult.status === "rejected" ? errorMessage(artifactsResult.reason) : null;
      const eventsError =
        eventsResult.status === "rejected" ? errorMessage(eventsResult.reason) : null;

      setRunStates((previous) => {
        const base = previous[runId] || createRunState();
        const next = { ...base, loading: false, loaded: true };
        if (run) {
          next.run = run;
          next.loadError = null;
          if (!base.initialized) {
            next.sourceCode = run.source_code ?? "";
            next.testCode = run.test_code ?? "";
            next.initialized = true;
          }
        } else if (loadError) {
          next.loadError = loadError;
        }
        if (artifacts) {
          next.artifacts = artifacts;
          next.artifactsError = null;
          const latestExecution = latestArtifact(artifacts, "execution");
          if (!base.execution && latestExecution) next.execution = latestExecution.content || null;
        } else if (artifactsError) {
          next.artifactsError = artifactsError;
        }
        if (events) {
          next.events = events;
          next.eventsError = null;
        } else if (eventsError) {
          next.eventsError = eventsError;
        }
        return { ...previous, [runId]: next };
      });

      if (run) {
        setRuns((previous) =>
          previous.map((item) => (item.id === run.id ? { ...item, ...run } : item)),
        );
      }
    }

    loadRun();

    return () => {
      cancelled = true;
    };
  }, [currentRunId, runLoadNonce]);

  /* ------------------------------------------------------ notice auto-hide */
  useEffect(() => {
    if (!notice || notice.kind === "error") return undefined;
    const timer = setTimeout(() => setNotice(null), 4500);
    return () => clearTimeout(timer);
  }, [notice]);

  /* ------------------------------------------------------ escape closes UI */
  useEffect(() => {
    if (!settingsOpen && !sidebarOpen) return undefined;
    function handleKeyDown(event) {
      if (event.key === "Escape") {
        setSettingsOpen(false);
        setSidebarOpen(false);
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [settingsOpen, sidebarOpen]);

  /* --------------------------------------------------------------- helpers */
  const refreshCalls = useCallback(async () => {
    setCallsState((previous) => ({ ...previous, loading: true, error: null }));
    try {
      const data = await api.listModelCalls(25);
      setCalls(Array.isArray(data) ? data : []);
      setCallsState({ loading: false, error: null });
    } catch (error) {
      setCallsState({ loading: false, error: errorMessage(error) });
    }
  }, []);

  function patchRunState(runId, updates) {
    if (!runId) return;
    setRunStates((previous) => {
      const base = previous[runId] || createRunState();
      const partial = typeof updates === "function" ? updates(base) : updates;
      return { ...previous, [runId]: { ...base, ...partial } };
    });
  }

  function appendArtifact(runId, artifact) {
    if (!runId || !artifact || !artifact.id) return;
    patchRunState(runId, (base) => {
      const existing = base.artifacts || [];
      const index = existing.findIndex((item) => item.id === artifact.id);
      const artifacts =
        index >= 0
          ? existing.map((item) => (item.id === artifact.id ? { ...item, ...artifact } : item))
          : [...existing, artifact];
      return { artifacts };
    });
  }

  async function refreshRunData(runId, { withCalls = false } = {}) {
    const [runResult, artifactsResult, eventsResult] = await Promise.allSettled([
      api.getRun(runId),
      api.listArtifacts(runId),
      api.listEvents(runId),
    ]);

    const run = runResult.status === "fulfilled" ? runResult.value : null;
    const artifacts =
      artifactsResult.status === "fulfilled" && Array.isArray(artifactsResult.value)
        ? artifactsResult.value
        : null;
    const events =
      eventsResult.status === "fulfilled" && Array.isArray(eventsResult.value)
        ? eventsResult.value
        : null;
    const loadError = runResult.status === "rejected" ? errorMessage(runResult.reason) : null;
    const artifactsError =
      artifactsResult.status === "rejected" ? errorMessage(artifactsResult.reason) : null;
    const eventsError =
      eventsResult.status === "rejected" ? errorMessage(eventsResult.reason) : null;

    setRunStates((previous) => {
      const base = previous[runId];
      if (!base) return previous;
      const next = { ...base, loading: false };
      if (run) {
        next.run = run;
        next.loadError = null;
      } else if (loadError) {
        next.loadError = loadError;
      }
      if (artifacts) {
        next.artifacts = artifacts;
        next.artifactsError = null;
        const latestExecution = latestArtifact(artifacts, "execution");
        if (!base.execution && latestExecution) next.execution = latestExecution.content || null;
      } else if (artifactsError) {
        next.artifactsError = artifactsError;
      }
      if (events) {
        next.events = events;
        next.eventsError = null;
      } else if (eventsError) {
        next.eventsError = eventsError;
      }
      return { ...previous, [runId]: next };
    });

    if (run) {
      setRuns((previous) =>
        previous.map((item) => (item.id === run.id ? { ...item, ...run } : item)),
      );
    }
    if (withCalls) await refreshCalls();
  }

  /* ------------------------------------------------------------- navigation */
  function openRun(runId) {
    if (!runId) return;
    setCurrentRunId(runId);
    setView("run");
    setSidebarOpen(false);
    setNotice(null);
    setRunStates((previous) => {
      const existing = previous[runId];
      if (existing) {
        return { ...previous, [runId]: { ...existing, loading: true, loadError: null } };
      }
      return { ...previous, [runId]: { ...createRunState(), loading: true } };
    });
    setRunLoadNonce((value) => value + 1);
  }

  function startNewRun() {
    setView("new");
    setNotice(null);
    setSidebarOpen(false);
  }

  function retryCurrentRun() {
    if (!currentRunId) return;
    patchRunState(currentRunId, {
      loading: true,
      loadError: null,
      artifactsError: null,
      eventsError: null,
    });
    setRunLoadNonce((value) => value + 1);
  }

  function reloadLists() {
    setProjectsState((previous) => ({ ...previous, loading: true, error: null }));
    setRunsState((previous) => ({ ...previous, loading: true, error: null }));
    setReloadToken((value) => value + 1);
  }

  /* ------------------------------------------------------------ create run */
  async function handleCreateRun(form) {
    setNotice(null);

    let run;
    try {
      run = await api.createRun({
        project_id: form.projectId,
        goal: form.goal,
        source_code: form.sourceCode,
        test_code: form.testCode,
      });
    } catch (error) {
      setNotice({ kind: "error", title: "Could not create run", message: errorMessage(error) });
      return false;
    }

    let execution = null;
    let executionError = null;
    try {
      execution = await api.sandboxExecute(run.id, {
        code: form.sourceCode,
        test_code: form.testCode,
        timeout: 20,
      });
    } catch (error) {
      executionError = errorMessage(error);
    }

    setRunStates((previous) => {
      const seeded = previous[run.id] || {
        ...createRunState(),
        run,
        sourceCode: form.sourceCode,
        testCode: form.testCode,
        initialized: true,
        loaded: true,
        loading: false,
      };
      return {
        ...previous,
        [run.id]: {
          ...seeded,
          run,
          execution: execution || seeded.execution || null,
        },
      };
    });
    setRuns((previous) => [run, ...previous.filter((item) => item.id !== run.id)]);
    setCurrentRunId(run.id);
    setView("run");
    setSidebarOpen(false);

    if (executionError) {
      setNotice({
        kind: "error",
        title: "Run created, but sandbox execution failed",
        message: executionError,
      });
    } else if (execution && execution.sandbox_available === false) {
      setNotice({
        kind: "info",
        title: "Sandbox unavailable",
        message:
          "The run was created, but the sandbox backend is not available. Check the execution panel and Settings.",
      });
    }
    return true;
  }

  /* ----------------------------------------------------------- run actions */
  async function handleAction(action) {
    const runId = currentRunId;
    const state = runId ? runStates[runId] : null;
    if (!runId || !state || !state.run) return;
    const busy = actionStates[runId] || {};
    if (busy[action] || Object.values(busy).some(Boolean)) return;

    setActionStates((previous) => ({
      ...previous,
      [runId]: { ...(previous[runId] || {}), [action]: true },
    }));
    setNotice(null);

    try {
      if (EDITOR_SYNC_ACTIONS.has(action)) {
        const currentRun = state.run || {};
        const nextSource = state.sourceCode ?? "";
        const nextTests = state.testCode ?? "";
        if (
          nextSource !== (currentRun.source_code ?? "") ||
          nextTests !== (currentRun.test_code ?? "")
        ) {
          const updated = await api.updateRun(runId, {
            source_code: nextSource,
            test_code: nextTests,
          });
          if (updated) patchRunState(runId, { run: { ...currentRun, ...updated } });
        }
      }
      switch (action) {
        case "execute": {
          const result = await api.sandboxExecute(runId, {
            code: state.sourceCode ?? "",
            test_code: state.testCode ?? "",
            timeout: 20,
          });
          patchRunState(runId, { execution: result || null });
          await refreshRunData(runId);
          if (result && result.sandbox_available === false) {
            setNotice({
              kind: "info",
              title: "Sandbox unavailable",
              message:
                "Execution returned without a working sandbox backend. Review the execution panel for details.",
            });
          }
          break;
        }
        case "analyze": {
          const artifact = await api.analyze(runId);
          appendArtifact(runId, artifact);
          await refreshRunData(runId, { withCalls: true });
          break;
        }
        case "propose-patch": {
          const artifact = await api.proposePatch(runId);
          appendArtifact(runId, artifact);
          await refreshRunData(runId, { withCalls: true });
          break;
        }
        case "generate-tests": {
          const artifact = await api.generateTests(runId);
          appendArtifact(runId, artifact);
          await refreshRunData(runId, { withCalls: true });
          break;
        }
        case "review": {
          const artifact = await api.review(runId, {});
          appendArtifact(runId, artifact);
          await refreshRunData(runId, { withCalls: true });
          break;
        }
        case "verify": {
          const payload = buildVerifyPayload(state);
          const result = await api.verify(runId, payload);
          const content =
            result?.content && typeof result.content === "object"
              ? result.content
              : {
                  verdict: result?.verdict,
                  summary: result?.summary,
                  checks: Array.isArray(result?.checks) ? result.checks : [],
                };
          appendArtifact(runId, {
            id: result?.id,
            kind: "verification",
            created_at: new Date().toISOString(),
            content,
          });
          await refreshRunData(runId);
          break;
        }
        case "security-scan": {
          const payload = buildSecurityPayload(state);
          const artifact = await api.securityScan(runId, payload);
          appendArtifact(runId, artifact);
          await refreshRunData(runId);
          break;
        }
        case "solve": {
          const result = await api.solve(runId, { max_attempts: 2 });
          const attempts = Array.isArray(result?.attempts) ? result.attempts : [];
          const lastAttempt = attempts.length > 0 ? attempts[attempts.length - 1] : null;
          const attemptNumber = lastAttempt?.attempt ?? attempts.length;
          const patch = lastAttempt?.patch && typeof lastAttempt.patch === "object" ? lastAttempt.patch : null;
          const patchContent =
            patch?.content && typeof patch.content === "object" ? patch.content : null;
          const verification =
            lastAttempt?.verification && typeof lastAttempt.verification === "object"
              ? lastAttempt.verification
              : null;

          // Show the last attempt's patch and verification immediately; the
          // refetch below then replaces these with the persisted artifacts.
          if (patch && patch.id && patchContent) {
            appendArtifact(runId, {
              id: patch.id,
              kind: "patch",
              created_at: patch.created_at || new Date().toISOString(),
              content: patchContent,
            });
          }
          if (verification && verification.id) {
            const checks = Array.isArray(verification.checks) ? verification.checks : [];
            appendArtifact(runId, {
              id: verification.id,
              kind: "verification",
              created_at: new Date().toISOString(),
              verdict: verification.verdict,
              summary: verification.summary,
              checks,
              content: {
                verdict: verification.verdict || result?.final_verdict || "unverified",
                summary: verification.summary || "",
                checks,
                patched_code: patchContent?.patched_code,
                diff: patchContent?.diff,
              },
            });
          }

          setNotice(
            result?.solved
              ? {
                  kind: "success",
                  title: "Auto-fix complete",
                  message: `Patch verified on attempt ${attemptNumber || 1}.`,
                }
              : {
                  kind: "info",
                  title: "Auto-fix finished",
                  message: "Auto-fix finished without a verified patch — see verification details.",
                },
          );
          await refreshRunData(runId, { withCalls: true });
          break;
        }
        default:
          break;
      }
    } catch (error) {
      setNotice({
        kind: "error",
        title: ACTION_ERROR_TITLES[action] || "Action failed",
        message: errorMessage(error),
      });
      if (AI_ACTIONS.has(action)) {
        // A failed call may still be recorded in the telemetry table.
        refreshCalls();
      }
    } finally {
      setActionStates((previous) => ({
        ...previous,
        [runId]: { ...(previous[runId] || {}), [action]: false },
      }));
    }
  }

  function handleSourceChange(value) {
    patchRunState(currentRunId, { sourceCode: value });
  }

  function handleTestChange(value) {
    patchRunState(currentRunId, { testCode: value });
  }

  function handleUsePatchedCode(code) {
    if (!currentRunId) return;
    if (typeof code !== "string" || !code.trim()) {
      setNotice({
        kind: "error",
        title: "Nothing to apply",
        message: "The latest patch proposal does not contain patched code.",
      });
      return;
    }
    patchRunState(currentRunId, { sourceCode: code });
    setNotice({ kind: "info", message: "Patched code loaded into the source editor." });
  }

  function handleUseGeneratedTests(code) {
    if (!currentRunId) return;
    if (typeof code !== "string" || !code.trim()) {
      setNotice({
        kind: "error",
        title: "Nothing to apply",
        message: "The latest test generation artifact does not contain test code.",
      });
      return;
    }
    patchRunState(currentRunId, { testCode: code });
    setNotice({ kind: "info", message: "Generated tests loaded into the tests editor." });
  }

  /* -------------------------------------------------------------- settings */
  async function loadSettingsData() {
    setModelStatus((previous) => ({ ...previous, loading: true, error: null }));
    setPolicy((previous) => ({ ...previous, loading: true, error: null }));

    const [statusResult, policyResult] = await Promise.allSettled([
      api.getModelsStatus(),
      api.getAiPolicy(),
    ]);

    if (statusResult.status === "fulfilled") {
      setModelStatus({ loading: false, error: null, data: statusResult.value || null });
    } else {
      setModelStatus((previous) => ({
        ...previous,
        loading: false,
        error: errorMessage(statusResult.reason),
      }));
    }

    if (policyResult.status === "fulfilled") {
      const data = policyResult.value || {};
      setPolicy(
        createPolicyState({
          loading: false,
          loaded: true,
          ai_policy: data.ai_policy || "local_only",
          allowed_providers: Array.isArray(data.allowed_providers) ? data.allowed_providers : [],
        }),
      );
    } else {
      setPolicy((previous) => ({
        ...previous,
        loading: false,
        error: errorMessage(policyResult.reason),
      }));
    }
  }

  function openSettings() {
    setSettingsOpen(true);
    setSidebarOpen(false);
    loadSettingsData();
  }

  function handlePolicyChange(next) {
    setPolicy((previous) => ({
      ...previous,
      ai_policy: next.ai_policy === "external_allowed" ? "external_allowed" : "local_only",
      allowed_providers: Array.isArray(next.allowed_providers)
        ? Array.from(new Set(next.allowed_providers))
        : [],
      error: null,
    }));
  }

  async function handleSavePolicy(draft) {
    setPolicy((previous) => ({ ...previous, saving: true, error: null }));
    try {
      const data = await api.updateAiPolicy({
        ai_policy: draft.ai_policy,
        allowed_providers: draft.allowed_providers,
      });
      setPolicy((previous) => ({
        ...previous,
        saving: false,
        loaded: true,
        error: null,
        ai_policy: data?.ai_policy || draft.ai_policy,
        allowed_providers: Array.isArray(data?.allowed_providers)
          ? data.allowed_providers
          : draft.allowed_providers,
      }));
      setNotice({
        kind: "success",
        title: "AI policy saved",
        message: "New AI tasks use the updated policy immediately.",
      });
      try {
        const status = await api.getModelsStatus();
        setModelStatus({ loading: false, error: null, data: status || null });
      } catch (error) {
        setModelStatus((previous) => ({
          ...previous,
          loading: false,
          error: errorMessage(error),
        }));
      }
    } catch (error) {
      setPolicy((previous) => ({ ...previous, saving: false, error: errorMessage(error) }));
      setNotice({
        kind: "error",
        title: "Could not update AI policy",
        message: errorMessage(error),
      });
    }
  }

  function handleSaveKey(nextKey) {
    const normalized = persistApiKey(nextKey);
    setApiKeyState(normalized);
    setNotice({
      kind: "success",
      title: "API key saved",
      message: "Stored in localStorage. Reloading workspace data…",
    });

    // Everything below is scoped to the API key, so reset and re-bootstrap.
    setProjects([]);
    setProjectsState({ loading: true, error: null });
    setNewRunProjectId("");
    setRuns([]);
    setRunsState({ loading: true, error: null });
    setRunStates({});
    setActionStates({});
    setCurrentRunId(null);
    setRunLoadNonce((value) => value + 1);
    setCalls([]);
    setCallsState({ loading: true, error: null });
    setModelStatus({ loading: true, error: null, data: null });
    setPolicy(createPolicyState());
    setView("new");
    setReloadToken((value) => value + 1);
  }

  /* ----------------------------------------------------------------- render */
  const selectedProjectId = projects.some((project) => project.id === newRunProjectId)
    ? newRunProjectId
    : (projects[0]?.id ?? "");
  const currentRunState = currentRunId ? runStates[currentRunId] : null;
  const currentActionState = currentRunId ? actionStates[currentRunId] || {} : {};

  return (
    <div className="app">
      <Sidebar
        open={sidebarOpen}
        view={view}
        currentRunId={currentRunId}
        runs={runs}
        runsState={runsState}
        modelStatus={modelStatus}
        onNewRun={startNewRun}
        onSelectRun={openRun}
        onOpenSettings={openSettings}
        onClose={() => setSidebarOpen(false)}
        onRetryRuns={reloadLists}
      />

      {sidebarOpen ? (
        <button
          type="button"
          className="sidebar-overlay"
          aria-label="Close navigation"
          onClick={() => setSidebarOpen(false)}
        />
      ) : null}

      <main className="main">
        <header className="mobile-topbar">
          <button
            type="button"
            className="icon-btn"
            onClick={() => setSidebarOpen(true)}
            aria-label="Open navigation"
          >
            <Icon name="menu" size={19} />
          </button>
          <span className="mobile-topbar__brand">
            <Icon name="zap" size={15} />
            CodePilot AI
          </span>
          <button
            type="button"
            className="icon-btn"
            onClick={openSettings}
            aria-label="Open settings"
          >
            <Icon name="settings" size={18} />
          </button>
        </header>

        {view === "run" && currentRunId ? (
          <RunWorkspace
            runState={currentRunState}
            actionState={currentActionState}
            onAction={handleAction}
            onSourceChange={handleSourceChange}
            onTestChange={handleTestChange}
            onUsePatch={handleUsePatchedCode}
            onUseTests={handleUseGeneratedTests}
            onRetry={retryCurrentRun}
            calls={calls}
            callsState={callsState}
            onRefreshCalls={refreshCalls}
          />
        ) : (
          <NewRunView
            projects={projects}
            projectsState={projectsState}
            projectId={selectedProjectId}
            onProjectChange={setNewRunProjectId}
            onReloadProjects={reloadLists}
            onCreate={handleCreateRun}
          />
        )}
      </main>

      {settingsOpen ? (
        <SettingsDrawer
          apiKey={apiKey}
          modelStatus={modelStatus}
          policy={policy}
          onClose={() => setSettingsOpen(false)}
          onSaveKey={handleSaveKey}
          onPolicyChange={handlePolicyChange}
          onSavePolicy={handleSavePolicy}
          onRetry={loadSettingsData}
        />
      ) : null}

      {notice ? <NoticeToast notice={notice} onDismiss={() => setNotice(null)} /> : null}
    </div>
  );
}
