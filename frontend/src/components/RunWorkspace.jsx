import { Fragment } from "react";
import CodeEditor from "./CodeEditor.jsx";
import Icon from "./Icon.jsx";
import Spinner from "./Spinner.jsx";
import {
  EventsTimeline,
  ExecutionPanel,
  ModelTelemetry,
  PatchPanel,
  RcaPanel,
  ReviewPanel,
  SecurityPanel,
  TestsPanel,
  VerificationPanel,
} from "./panels.jsx";
import { formatDateTime, formatFullDateTime, humanize, latestArtifact, toneForRunStatus } from "../utils.js";

const ACTIONS = [
  {
    id: "solve",
    label: "Auto-fix & verify",
    icon: "zap",
    variant: "primary",
    emphasis: true,
    title: "Generate, verify and retry patches automatically (up to 2 attempts)",
  },
  { id: "execute", label: "Run code", icon: "play", variant: "accent", dividerAfter: true },
  { id: "analyze", label: "Analyze with AI", icon: "sparkles", variant: "secondary" },
  { id: "propose-patch", label: "Propose patch", icon: "wrench", variant: "secondary" },
  { id: "generate-tests", label: "Generate tests", icon: "flask", variant: "secondary" },
  { id: "review", label: "Review patch", icon: "eye", variant: "secondary" },
  { id: "verify", label: "Verify patch", icon: "shield-check", variant: "success" },
  { id: "security-scan", label: "Security scan", icon: "shield", variant: "secondary" },
];

function ActionButton({ action, busy, disabled, title, onAction }) {
  return (
    <button
      type="button"
      className={`btn btn-${action.variant} action-btn${action.emphasis ? " action-btn--hero" : ""}`}
      onClick={() => onAction(action.id)}
      disabled={disabled}
      title={title || undefined}
      aria-busy={busy ? "true" : undefined}
    >
      {busy ? <Spinner size={14} label={`${action.label} in progress`} /> : <Icon name={action.icon} size={15} />}
      <span>{busy ? `${action.label}…` : action.label}</span>
    </button>
  );
}

export default function RunWorkspace({
  runState,
  actionState,
  onAction,
  onSourceChange,
  onTestChange,
  onUsePatch,
  onUseTests,
  onRetry,
  calls,
  callsState,
  onRefreshCalls,
}) {
  if (!runState || (!runState.run && runState.loading && !runState.loadError)) {
    return (
      <div className="view workspace">
        <div className="card workspace-loading" role="status">
          <Spinner size={18} label="Loading run" />
          <div>
            <strong>Loading run…</strong>
            <span>Fetching run details, artifacts and events.</span>
          </div>
        </div>
        <div className="card skeleton skeleton--panel" />
        <div className="card skeleton skeleton--panel skeleton--tall" />
      </div>
    );
  }

  if (!runState.run) {
    return (
      <div className="view workspace">
        <div className="card workspace-error" role="alert">
          <span className="workspace-error__icon" aria-hidden="true">
            <Icon name="alert-circle" size={22} />
          </span>
          <div className="workspace-error__text">
            <h2>Could not load this run</h2>
            <p>{runState.loadError || "The run could not be found."}</p>
          </div>
          <button type="button" className="btn btn-primary" onClick={onRetry}>
            <Icon name="refresh" size={14} />
            Retry
          </button>
        </div>
      </div>
    );
  }

  const run = runState.run;
  const busyActions = actionState || {};
  const activeAction = ACTIONS.find((action) => busyActions[action.id]);
  const anyBusy = Boolean(activeAction);
  const artifacts = Array.isArray(runState.artifacts) ? runState.artifacts : [];
  const events = Array.isArray(runState.events) ? runState.events : [];
  const sourceCode = runState.sourceCode ?? "";
  const testCode = runState.testCode ?? "";
  const execution = runState.execution || null;

  const rcaArtifact = latestArtifact(artifacts, "rca");
  const patchArtifact = latestArtifact(artifacts, "patch");
  const testsArtifact = latestArtifact(artifacts, "tests");
  const reviewArtifact = latestArtifact(artifacts, "review");
  const verificationArtifact = latestArtifact(artifacts, "verification");
  const securityArtifact = latestArtifact(artifacts, "security");

  const patchCode =
    typeof patchArtifact?.content?.patched_code === "string" ? patchArtifact.content.patched_code : "";
  const generatedTests =
    typeof testsArtifact?.content?.tests === "string" ? testsArtifact.content.tests : "";

  // Auto-fix needs tests to verify against: either persisted on the run or
  // typed into the tests editor.
  const canSolve = Boolean((run.test_code || "").trim() || testCode.trim());
  const hasResults = Boolean(
    execution ||
      rcaArtifact ||
      patchArtifact ||
      testsArtifact ||
      reviewArtifact ||
      verificationArtifact ||
      securityArtifact,
  );
  const refreshing = Boolean(runState.loading && runState.loaded);
  const loadWarning = runState.loadError || runState.artifactsError || null;

  return (
    <div className="view workspace">
      <header className="card run-header">
        <div className="run-header__main">
          <div className="run-header__crumb">
            <Icon name="code" size={14} />
            Run workspace
          </div>
          <h1 className="run-header__goal">{run.goal}</h1>
          <div className="run-header__meta">
            <span className={`pill pill--${toneForRunStatus(run.status)}`}>
              <span className="pill__dot" aria-hidden="true" />
              {humanize(run.status)}
            </span>
            <span className="meta-item">
              <Icon name="activity" size={13} />
              Stage: <code className="inline-code">{run.current_stage || "—"}</code>
            </span>
            <span className="meta-item">Version {run.version ?? "—"}</span>
            <span className="meta-item">
              <Icon name="clock" size={13} />
              <time dateTime={run.created_at || undefined} title={formatFullDateTime(run.created_at)}>
                {formatDateTime(run.created_at)}
              </time>
            </span>
            <span className="meta-item meta-item--id">
              Run ID <code className="inline-code run-id">{run.id}</code>
            </span>
          </div>
        </div>
        {refreshing ? (
          <span className="mini-loading" role="status">
            <Spinner size={12} label="Refreshing run" />
            Refreshing…
          </span>
        ) : null}
      </header>

      {loadWarning ? (
        <div className="callout callout--amber callout--page" role="alert">
          <Icon name="alert-triangle" size={15} />
          <div className="callout__grow">
            <strong>Some run data could not be refreshed.</strong>
            <p>{loadWarning}</p>
          </div>
          <button type="button" className="btn btn-xs btn-secondary" onClick={onRetry}>
            <Icon name="refresh" size={12} />
            Retry
          </button>
        </div>
      ) : null}

      <section className="card editor-card" aria-label="Editable code and tests">
        <div className="section-head">
          <div>
            <h2 className="section-title">Code under test</h2>
            <p className="section-sub">
              Edit the working copy. Actions use this editor content unless noted; AI tasks are
              grounded in the saved run and its latest artifacts.
            </p>
          </div>
        </div>
        <div className="editor-grid">
          <CodeEditor
            label="Source code"
            hint="solution.py"
            value={sourceCode}
            onChange={onSourceChange}
            placeholder="The Python program under test…"
            actions={
              patchCode ? (
                <button
                  type="button"
                  className="btn btn-xs btn-accent"
                  onClick={() => onUsePatch(patchCode)}
                  disabled={anyBusy || sourceCode === patchCode}
                  title={
                    sourceCode === patchCode
                      ? "The editor already contains the proposed patch"
                      : "Replace the source editor with the proposed patch"
                  }
                >
                  <Icon name="wrench" size={12} />
                  Use patched code
                </button>
              ) : null
            }
          />
          <CodeEditor
            label="Tests"
            hint="plain assert functions using `solution`"
            value={testCode}
            onChange={onTestChange}
            placeholder="Define test_* functions that call solution.<fn>(…)"
            actions={
              generatedTests ? (
                <button
                  type="button"
                  className="btn btn-xs btn-secondary"
                  onClick={() => onUseTests(generatedTests)}
                  disabled={anyBusy || testCode === generatedTests}
                  title={
                    testCode === generatedTests
                      ? "The editor already contains the generated tests"
                      : "Replace the tests editor with the generated tests"
                  }
                >
                  <Icon name="flask" size={12} />
                  Use generated tests
                </button>
              ) : null
            }
          />
        </div>
      </section>

      <section className="card toolbar" aria-label="Run actions">
        <div className="toolbar__buttons">
          {ACTIONS.map((action) => {
            const missingTests = action.id === "solve" && !canSolve;
            return (
              <Fragment key={action.id}>
                <ActionButton
                  action={action}
                  busy={Boolean(busyActions[action.id])}
                  disabled={anyBusy || refreshing || missingTests}
                  title={
                    missingTests ? "Add tests to enable verified auto-fix" : action.title
                  }
                  onAction={onAction}
                />
                {action.dividerAfter ? (
                  <span className="toolbar__divider" aria-hidden="true" />
                ) : null}
              </Fragment>
            );
          })}
        </div>
        <p
          className={`toolbar__hint${!activeAction && !canSolve ? " toolbar__hint--warn" : ""}`}
          role="status"
        >
          {activeAction ? (
            <>
              <Spinner size={12} label={`${activeAction.label} in progress`} />
              <span>
                {activeAction.id === "solve"
                  ? "Auto-fix & verify is running — proposing, testing and verifying patches (up to 2 attempts). This can take a while."
                  : `${activeAction.label} is running — this can take a few seconds.`}
              </span>
            </>
          ) : !canSolve ? (
            <>
              <Icon name="alert-triangle" size={13} />
              <span>
                Auto-fix needs tests to verify a patch. Add tests to the Tests editor (or create a
                run with tests) to enable verified auto-fix.
              </span>
            </>
          ) : (
            <span>
              Auto-fix tries up to 2 patch-and-verify attempts until the patch is verified. Verify
              checks the latest patch (or your edited source) plus the latest generated tests.
              Security scan inspects your edited source, or the latest patch if the editor still
              holds the original code.
            </span>
          )}
        </p>
      </section>

      <section className="results" aria-label="Run results">
        <div className="results__head">
          <h2 className="section-title">Results</h2>
          <span className="results__hint">Latest artifact of each kind is shown</span>
        </div>

        {hasResults ? (
          <div className="panels-grid">
            {execution ? <ExecutionPanel execution={execution} /> : null}
            {rcaArtifact ? <RcaPanel artifact={rcaArtifact} /> : null}
            {patchArtifact ? (
              <PatchPanel
                artifact={patchArtifact}
                onUsePatch={onUsePatch}
                disabled={anyBusy}
              />
            ) : null}
            {testsArtifact ? (
              <TestsPanel
                artifact={testsArtifact}
                onUseTests={onUseTests}
                disabled={anyBusy}
              />
            ) : null}
            {reviewArtifact ? <ReviewPanel artifact={reviewArtifact} /> : null}
            {verificationArtifact ? <VerificationPanel artifact={verificationArtifact} /> : null}
            {securityArtifact ? <SecurityPanel artifact={securityArtifact} /> : null}
          </div>
        ) : (
          <div className="card empty-state">
            <span className="empty-state__icon" aria-hidden="true">
              <Icon name="terminal" size={22} />
            </span>
            <div>
              <h3>No results yet</h3>
              <p>
                Click <strong>Auto-fix &amp; verify</strong> to patch and verify this run
                automatically, <strong>Run code</strong> to execute the editors in the sandbox, or
                start with <strong>Analyze with AI</strong>. Panels appear here as artifacts are
                produced.
              </p>
            </div>
          </div>
        )}
      </section>

      <section className="panels-grid panels-grid--bottom" aria-label="Activity and telemetry">
        <EventsTimeline
          events={events}
          error={runState.eventsError || null}
          loading={Boolean(runState.loading)}
          onRetry={onRetry}
        />
        <ModelTelemetry
          calls={calls}
          callsState={callsState}
          onRefresh={onRefreshCalls}
          currentRunId={run.id}
        />
      </section>
    </div>
  );
}
