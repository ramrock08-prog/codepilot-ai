import Icon from "./Icon.jsx";
import Spinner from "./Spinner.jsx";
import {
  checkCountChips,
  diffLineClass,
  diffStats,
  eventDisplay,
  executionVerdict,
  formatBackend,
  formatConfidence,
  formatFullDateTime,
  formatLatency,
  formatNumber,
  formatProvider,
  formatSeconds,
  formatTask,
  formatTime,
  humanize,
  iconForVerificationVerdict,
  normalizeDiffLines,
  toneForCallOutcome,
  toneForCheckStatus,
  toneForConfidence,
  toneForExecutionVerdict,
  toneForRisk,
  toneForSeverity,
  toneForVerificationVerdict,
  truncate,
} from "../utils.js";

/* ------------------------------------------------------------ primitives */

function Panel({ icon, title, kicker, badge = null, actions = null, wide = false, children }) {
  return (
    <article className={`panel card${wide ? " panel--wide" : ""}`}>
      <header className="panel__head">
        <div className="panel__title-wrap">
          <span className="panel__icon" aria-hidden="true">
            <Icon name={icon} size={16} />
          </span>
          <div className="panel__titles">
            <h3 className="panel__title">{title}</h3>
            {kicker ? <p className="panel__kicker">{kicker}</p> : null}
          </div>
        </div>
        {badge || actions ? (
          <div className="panel__head-side">
            {badge}
            {actions}
          </div>
        ) : null}
      </header>
      <div className="panel__body">{children}</div>
    </article>
  );
}

function Stat({ label, value, tone = "slate", mono = false }) {
  return (
    <div className="stat">
      <span className="stat__label">{label}</span>
      <span className={`stat__value stat__value--${tone}${mono ? " mono" : ""}`}>{value}</span>
    </div>
  );
}

function MetaFooter({ meta }) {
  if (!meta || typeof meta !== "object") return null;
  const bits = [];
  if (meta.provider || meta.model) {
    bits.push({
      label: "Model",
      value: [meta.provider ? formatProvider(meta.provider) : null, meta.model].filter(Boolean).join(" / "),
    });
  }
  if (meta.latency_ms != null) {
    bits.push({ label: "Latency", value: formatLatency(meta.latency_ms) });
  }
  if (meta.cached != null) {
    bits.push({ label: "Response", value: meta.cached ? "Cached" : "Fresh call" });
  }
  if (meta.input_tokens != null || meta.output_tokens != null) {
    bits.push({
      label: "Tokens",
      value: `${formatNumber(meta.input_tokens)} in / ${formatNumber(meta.output_tokens)} out`,
    });
  }
  if (Array.isArray(meta.attempts) && meta.attempts.length > 1) {
    bits.push({ label: "Attempts", value: String(meta.attempts.length) });
  }
  if (bits.length === 0) return null;
  return (
    <footer className="meta-footer">
      {bits.map((bit) => (
        <span key={bit.label} className="meta-chip">
          <span className="meta-chip__label">{bit.label}</span>
          {bit.value}
        </span>
      ))}
    </footer>
  );
}

function DiffBlock({ diff, emptyText = "No diff available." }) {
  if (typeof diff !== "string" || !diff.trim()) {
    return <p className="muted">{emptyText}</p>;
  }
  const lines = normalizeDiffLines(diff);
  return (
    <pre className="diff-block">
      {lines.map((line, index) => {
        const cls = diffLineClass(line);
        return (
          <span key={index} className={`diff-line${cls ? ` ${cls}` : ""}`}>
            {line || " "}
          </span>
        );
      })}
    </pre>
  );
}

/* ------------------------------------------------------------- execution */

export function ExecutionPanel({ execution }) {
  const data = execution || {};
  const verdict = executionVerdict(data);
  const verdictTone = toneForExecutionVerdict(verdict);
  const failures = Array.isArray(data.test_failures) ? data.test_failures : [];
  const symptoms = Array.isArray(data.symptoms) ? data.symptoms : [];
  const sandboxAvailable = data.sandbox_available !== false;
  const stdout = typeof data.stdout === "string" ? data.stdout : "";
  const stderr = typeof data.stderr === "string" ? data.stderr : "";
  const hasTests = data.tests_run != null;
  const testsTone = !hasTests
    ? "slate"
    : data.tests_failed > 0
      ? "red"
      : "green";
  const exitTone =
    data.exit_code == null ? "slate" : data.exit_code === 0 ? "green" : "red";

  return (
    <Panel
      wide
      icon="terminal"
      title="Execution"
      kicker="Sandbox result for the code and tests currently in the editors"
      badge={<span className={`pill pill--lg pill--${verdictTone}`}>{humanize(verdict)}</span>}
    >
      {data.verdict_reason ? <p className="lead">{data.verdict_reason}</p> : null}

      {!sandboxAvailable ? (
        <div className="callout callout--amber" role="status">
          <Icon name="alert-triangle" size={15} />
          <div>
            <strong>Sandbox backend unavailable.</strong> Execution evidence may be incomplete; check
            the runtime configuration before relying on this result.
          </div>
        </div>
      ) : null}

      {data.timed_out ? (
        <div className="callout callout--red" role="status">
          <Icon name="clock" size={15} />
          <div>
            <strong>Execution timed out</strong> after {formatSeconds(data.execution_time)}.
          </div>
        </div>
      ) : null}

      <div className="stat-grid">
        <Stat label="Exit code" value={data.exit_code ?? "—"} tone={exitTone} mono />
        <Stat
          label="Tests passed"
          value={hasTests ? `${data.tests_passed ?? 0} / ${data.tests_run}` : "—"}
          tone={testsTone}
          mono
        />
        <Stat
          label="Sandbox backend"
          value={data.backend ? formatBackend(data.backend) : "—"}
          mono
        />
        <Stat label="Execution time" value={formatSeconds(data.execution_time)} mono />
        <Stat
          label="Severity"
          value={data.severity ? humanize(data.severity) : "—"}
          tone={toneForSeverity(data.severity)}
        />
        <Stat
          label="Sandbox"
          value={sandboxAvailable ? "Available" : "Unavailable"}
          tone={sandboxAvailable ? "green" : "red"}
        />
      </div>

      {failures.length > 0 ? (
        <div className="sub-section">
          <h4 className="sub-title">
            Test failures <span className="count-badge">{failures.length}</span>
          </h4>
          <ul className="failure-list">
            {failures.map((failure, index) => (
              <li key={index}>
                <pre className="code-block code-block--error">
                  {typeof failure === "string" ? failure : JSON.stringify(failure, null, 2)}
                </pre>
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      {symptoms.length > 0 ? (
        <div className="chips-row chips-row--symptoms">
          {symptoms.map((symptom, index) => {
            const label =
              typeof symptom === "string"
                ? symptom
                : `${symptom?.error_type || "symptom"}${
                    symptom?.error_message ? `: ${truncate(symptom.error_message, 100)}` : ""
                  }`;
            return (
              <span key={index} className="chip chip--amber" title={label}>
                <Icon name="alert-triangle" size={12} />
                {label}
              </span>
            );
          })}
        </div>
      ) : null}

      <div className="io-grid">
        <div className="io-block">
          <div className="io-block__head">stdout</div>
          <pre className={`code-block code-block--out${stdout.trim() ? "" : " code-block--muted"}`}>
            {stdout.trim() ? stdout : "No stdout output."}
          </pre>
        </div>
        <div className="io-block">
          <div className="io-block__head io-block__head--err">stderr</div>
          <pre className={`code-block code-block--err${stderr.trim() ? "" : " code-block--muted"}`}>
            {stderr.trim() ? stderr : "No stderr output."}
          </pre>
        </div>
      </div>
    </Panel>
  );
}

/* ------------------------------------------------------- root cause (RCA) */

export function RcaPanel({ artifact }) {
  const content = artifact?.content && typeof artifact.content === "object" ? artifact.content : {};
  const evidence = Array.isArray(content.evidence) ? content.evidence : [];
  const confidenceTone = toneForConfidence(content.confidence);
  const suspectedLine =
    content.suspected_line === null || content.suspected_line === undefined || content.suspected_line === ""
      ? "—"
      : typeof content.suspected_line === "number"
        ? `Line ${content.suspected_line}`
        : String(content.suspected_line);

  return (
    <Panel
      wide
      icon="sparkles"
      title="Root cause analysis"
      kicker="AI hypothesis grounded in the run goal, code, tests and execution output"
      badge={
        <span className={`pill pill--${confidenceTone}`}>
          Confidence {formatConfidence(content.confidence)}
        </span>
      }
    >
      <div className="rca-grid">
        <div className="rca-main">
          <h4 className="sub-title">Root cause</h4>
          <p className="statement">{content.root_cause || "No root cause was returned."}</p>

          {content.explanation ? (
            <>
              <h4 className="sub-title">Explanation</h4>
              <p className="prose">{content.explanation}</p>
            </>
          ) : null}

          {content.recommended_fix ? (
            <div className="fix-box">
              <div className="fix-box__head">
                <Icon name="wrench" size={14} />
                Recommended fix
              </div>
              <p>{content.recommended_fix}</p>
            </div>
          ) : null}
        </div>

        <aside className="rca-side">
          <div className="side-fact">
            <span className="side-fact__label">Error category</span>
            <span className="chip chip--slate">{humanize(content.error_category || "unknown")}</span>
          </div>
          <div className="side-fact">
            <span className="side-fact__label">Suspected line</span>
            <code className="inline-code">{suspectedLine}</code>
          </div>
          <div className="side-fact">
            <span className="side-fact__label">
              Evidence <span className="count-badge">{evidence.length}</span>
            </span>
            {evidence.length > 0 ? (
              <ul className="evidence-list">
                {evidence.map((quote, index) => (
                  <li key={index}>
                    <blockquote>{typeof quote === "string" ? quote : JSON.stringify(quote)}</blockquote>
                  </li>
                ))}
              </ul>
            ) : (
              <span className="muted">No evidence quotes provided.</span>
            )}
          </div>
        </aside>
      </div>
      <MetaFooter meta={content._meta} />
    </Panel>
  );
}

/* ----------------------------------------------------------- patch + diff */

export function PatchPanel({ artifact, onUsePatch, disabled = false }) {
  const content = artifact?.content && typeof artifact.content === "object" ? artifact.content : {};
  const changes = Array.isArray(content.changes) ? content.changes : [];
  const stats = diffStats(content.diff);
  const patchCode = typeof content.patched_code === "string" ? content.patched_code : "";

  return (
    <Panel
      wide
      icon="wrench"
      title="Patch proposal"
      kicker="Smallest proposed change to fix the defect"
      badge={
        <span className={`pill pill--${toneForRisk(content.risk)}`}>
          Risk: {humanize(content.risk || "unknown")}
        </span>
      }
      actions={
        <button
          type="button"
          className="btn btn-accent btn-sm"
          onClick={() => onUsePatch(patchCode)}
          disabled={disabled || !patchCode}
          title="Replace the source editor content with this patch"
        >
          <Icon name="arrow-right" size={14} />
          Use patched code
        </button>
      }
    >
      {content.root_cause ? <p className="lead">{content.root_cause}</p> : null}
      {content.explanation ? <p className="prose">{content.explanation}</p> : null}

      {changes.length > 0 ? (
        <div className="sub-section">
          <h4 className="sub-title">
            Changes <span className="count-badge">{changes.length}</span>
          </h4>
          <ol className="changes-list">
            {changes.map((change, index) => (
              <li key={index}>{typeof change === "string" ? change : JSON.stringify(change)}</li>
            ))}
          </ol>
        </div>
      ) : null}

      <div className="diff-wrap">
        <div className="diff-head">
          <span>Unified diff</span>
          {stats.added > 0 || stats.removed > 0 ? (
            <span className="diff-stats">
              <span className="diff-stats__add">+{stats.added}</span>
              <span className="diff-stats__del">-{stats.removed}</span>
            </span>
          ) : null}
        </div>
        <DiffBlock diff={content.diff} emptyText="No diff was returned for this patch." />
      </div>

      <MetaFooter meta={content._meta} />
    </Panel>
  );
}

/* ---------------------------------------------------------- generated tests */

export function TestsPanel({ artifact, onUseTests, disabled = false }) {
  const content = artifact?.content && typeof artifact.content === "object" ? artifact.content : {};
  const summary = Array.isArray(content.test_summary) ? content.test_summary : [];
  const tests = typeof content.tests === "string" ? content.tests : "";

  return (
    <Panel
      icon="flask"
      title="Generated tests"
      kicker="Regression tests written against the patched code"
      actions={
        <button
          type="button"
          className="btn btn-secondary btn-sm"
          onClick={() => onUseTests(tests)}
          disabled={disabled || !tests}
          title="Replace the tests editor content with these generated tests"
        >
          <Icon name="arrow-right" size={14} />
          Use generated tests
        </button>
      }
    >
      {content.rationale ? <p className="prose">{content.rationale}</p> : null}

      {summary.length > 0 ? (
        <div className="chips-row">
          {summary.map((item, index) => (
            <span key={index} className="chip chip--blue">
              <Icon name="check" size={12} />
              {typeof item === "string" ? item : JSON.stringify(item)}
            </span>
          ))}
        </div>
      ) : null}

      {tests ? (
        <div className="code-wrap">
          <div className="code-wrap__head">
            <Icon name="code" size={12} />
            generated tests
          </div>
          <pre className="code-block code-block--tall">{tests}</pre>
        </div>
      ) : (
        <p className="muted">No test code was returned.</p>
      )}

      <MetaFooter meta={content._meta} />
    </Panel>
  );
}

/* ----------------------------------------------------------------- review */

export function ReviewPanel({ artifact }) {
  const content = artifact?.content && typeof artifact.content === "object" ? artifact.content : {};
  const concerns = Array.isArray(content.concerns) ? content.concerns : [];

  return (
    <Panel
      icon="eye"
      title="Patch review"
      kicker="Side effects, regressions and unnecessary changes"
      badge={
        <span className={`pill pill--${toneForRisk(content.risk)}`}>
          Risk: {humanize(content.risk || "unknown")}
        </span>
      }
    >
      {content.summary ? <p className="prose">{content.summary}</p> : null}

      <h4 className="sub-title">
        Concerns <span className="count-badge">{concerns.length}</span>
      </h4>
      {concerns.length > 0 ? (
        <ul className="concerns-list">
          {concerns.map((concern, index) => (
            <li key={index}>
              <Icon name="alert-triangle" size={14} />
              <span>{typeof concern === "string" ? concern : JSON.stringify(concern)}</span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="muted">No concerns raised.</p>
      )}

      <MetaFooter meta={content._meta} />
    </Panel>
  );
}

/* ------------------------------------------------------------- verification */

const CHECK_ICONS = {
  passed: "check",
  failed: "x-circle",
  skipped: "minus-circle",
  error: "alert-triangle",
};

export function VerificationPanel({ artifact }) {
  const raw = artifact?.content && typeof artifact.content === "object" ? artifact.content : {};
  const content = {
    ...raw,
    verdict: raw.verdict || artifact?.verdict || "unverified",
    summary: raw.summary || artifact?.summary || "",
    checks: Array.isArray(raw.checks) ? raw.checks : Array.isArray(artifact?.checks) ? artifact.checks : [],
  };
  const verdict = content.verdict;
  const verdictTone = toneForVerificationVerdict(verdict);
  const checks = content.checks;

  return (
    <Panel
      wide
      icon="shield-check"
      title="Patch verification"
      kicker="Evidence-based checks: syntax, tests, regressions, generated tests and security"
      badge={
        <span className={`pill pill--xl pill--${verdictTone}`}>
          <Icon name={iconForVerificationVerdict(verdict)} size={15} />
          {humanize(verdict)}
        </span>
      }
    >
      <p className="statement statement--strong">
        {content.summary || "No verification summary was returned."}
      </p>

      {checks.length > 0 ? (
        <ul className="checks-list">
          {checks.map((check, index) => {
            const status = check?.status || "skipped";
            const statusTone = toneForCheckStatus(status);
            const chips = checkCountChips(check);
            return (
              <li
                key={`${check?.level || "check"}-${index}`}
                className={`check-row check-row--${status}`}
              >
                <span className="check-row__level">{check?.level || "—"}</span>
                <span className={`check-row__icon check-row__icon--${statusTone}`}>
                  <Icon name={CHECK_ICONS[status] || "minus-circle"} size={16} />
                </span>
                <div className="check-row__main">
                  <div className="check-row__top">
                    <span className="check-row__name">{check?.name || "Unnamed check"}</span>
                    <span className={`check-row__status check-row__status--${statusTone}`}>
                      {humanize(status)}
                    </span>
                  </div>
                  {check?.detail ? <p className="check-row__detail">{check.detail}</p> : null}
                  {chips.length > 0 ? (
                    <div className="chips-row chips-row--tight">
                      {chips.map((chip, chipIndex) => (
                        <span key={chipIndex} className="chip chip--slate">
                          {chip}
                        </span>
                      ))}
                    </div>
                  ) : null}
                </div>
              </li>
            );
          })}
        </ul>
      ) : (
        <p className="muted">No verification checks were returned.</p>
      )}

      {content.diff ? (
        <details className="details">
          <summary>View verified diff</summary>
          <DiffBlock diff={content.diff} />
        </details>
      ) : null}
    </Panel>
  );
}

/* ------------------------------------------------------------ security scan */

export function SecurityPanel({ artifact }) {
  const content = artifact?.content && typeof artifact.content === "object" ? artifact.content : {};
  const findings = Array.isArray(content.findings) ? content.findings : [];
  const errors = Array.isArray(content.errors) ? content.errors : [];
  const computedHigh = findings.filter((finding) =>
    ["high", "critical"].includes(String(finding?.severity || "").toLowerCase()),
  ).length;
  const high =
    typeof content.high_severity_count === "number" ? content.high_severity_count : computedHigh;

  return (
    <Panel
      wide
      icon="shield"
      title="Security scan"
      kicker="Static analysis (Ruff + Bandit) of the scanned Python source"
      badge={
        <span className={`pill pill--lg pill--${high > 0 ? "red" : "green"}`}>
          {high} high severity
        </span>
      }
    >
      <div className="chips-row">
        <span className={`chip ${content.ruff_available ? "chip--green" : "chip--slate"}`}>
          <Icon name={content.ruff_available ? "check" : "minus-circle"} size={12} />
          Ruff {content.ruff_available ? "available" : "unavailable"}
        </span>
        <span className={`chip ${content.bandit_available ? "chip--green" : "chip--slate"}`}>
          <Icon name={content.bandit_available ? "check" : "minus-circle"} size={12} />
          Bandit {content.bandit_available ? "available" : "unavailable"}
        </span>
        <span className="chip chip--slate">
          {findings.length} finding{findings.length === 1 ? "" : "s"}
        </span>
      </div>

      {errors.length > 0 ? (
        <div className="callout callout--amber" role="status">
          <Icon name="alert-triangle" size={15} />
          <div>
            <strong>Scanner notes</strong>
            <ul className="plain-list">
              {errors.map((item, index) => (
                <li key={index}>{typeof item === "string" ? item : JSON.stringify(item)}</li>
              ))}
            </ul>
          </div>
        </div>
      ) : null}

      {findings.length > 0 ? (
        <div className="table-scroll">
          <table className="data-table findings-table">
            <thead>
              <tr>
                <th>Severity</th>
                <th>Rule</th>
                <th>Source</th>
                <th>Line</th>
                <th>Message</th>
              </tr>
            </thead>
            <tbody>
              {findings.map((finding, index) => (
                <tr key={`${finding?.rule_id || "rule"}-${index}`}>
                  <td>
                    <span className={`pill pill--${toneForSeverity(finding?.severity)}`}>
                      {humanize(finding?.severity || "unknown")}
                    </span>
                  </td>
                  <td>
                    <code className="inline-code">{finding?.rule_id || "—"}</code>
                  </td>
                  <td>{humanize(finding?.source || "—")}</td>
                  <td className="nowrap">
                    <code className="inline-code">
                      {finding?.line_number ?? "—"}
                      {finding?.column_number != null ? `:${finding.column_number}` : ""}
                    </code>
                  </td>
                  <td>{finding?.message || "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="empty-inline">
          <Icon name="shield-check" size={16} />
          <span>No security findings reported.</span>
        </div>
      )}
    </Panel>
  );
}

/* ------------------------------------------------------------ events timeline */

export function EventsTimeline({ events, error = null, loading = false, onRetry = null }) {
  const list = Array.isArray(events) ? events : [];

  return (
    <article className="panel card">
      <header className="panel__head">
        <div className="panel__title-wrap">
          <span className="panel__icon" aria-hidden="true">
            <Icon name="activity" size={16} />
          </span>
          <div className="panel__titles">
            <h3 className="panel__title">Activity timeline</h3>
            <p className="panel__kicker">State changes and workflow steps recorded for this run</p>
          </div>
        </div>
        <span className="count-badge">{list.length}</span>
      </header>
      <div className="panel__body">
        {error ? (
          <div className="callout callout--red" role="alert">
            <Icon name="alert-circle" size={15} />
            <div className="callout__grow">
              <strong>Could not load events.</strong>
              <p>{error}</p>
            </div>
            {onRetry ? (
              <button type="button" className="btn btn-xs btn-secondary" onClick={onRetry}>
                <Icon name="refresh" size={12} />
                Retry
              </button>
            ) : null}
          </div>
        ) : null}

        {!error && loading && list.length === 0 ? (
          <div className="loading-inline">
            <Spinner size={14} />
            Loading events…
          </div>
        ) : null}

        {!error && !loading && list.length === 0 ? (
          <p className="muted">No events recorded yet for this run.</p>
        ) : null}

        {list.length > 0 ? (
          <ol className="timeline">
            {list.map((event) => {
              const display = eventDisplay(event);
              const rawTitle = event?.payload ? JSON.stringify(event.payload) : event?.event_type || "";
              return (
                <li key={event?.id || `${event?.event_type}-${event?.created_at}`} className="timeline__item">
                  <span className="timeline__dot" aria-hidden="true" />
                  <div className="timeline__body">
                    <div className="timeline__top">
                      <span className="timeline__title" title={rawTitle}>
                        {display.title}
                      </span>
                      <time
                        className="timeline__time"
                        dateTime={event?.created_at || undefined}
                        title={formatFullDateTime(event?.created_at)}
                      >
                        {formatTime(event?.created_at)}
                      </time>
                    </div>
                    {display.summary ? <p className="timeline__payload">{display.summary}</p> : null}
                  </div>
                </li>
              );
            })}
          </ol>
        ) : null}
      </div>
    </article>
  );
}

/* ----------------------------------------------------------- model telemetry */

export function ModelTelemetry({ calls, callsState, onRefresh, currentRunId }) {
  const totalCalls = Array.isArray(calls) ? calls.length : 0;
  const list = Array.isArray(calls) ? calls.slice(0, 8) : [];
  const loading = Boolean(callsState?.loading);
  const error = callsState?.error || null;

  return (
    <article className="panel card">
      <header className="panel__head">
        <div className="panel__title-wrap">
          <span className="panel__icon" aria-hidden="true">
            <Icon name="cpu" size={16} />
          </span>
          <div className="panel__titles">
            <h3 className="panel__title">Model telemetry</h3>
            <p className="panel__kicker">Recent AI provider calls across this workspace</p>
          </div>
        </div>
        <button
          type="button"
          className="btn btn-xs btn-secondary"
          onClick={() => onRefresh()}
          disabled={loading}
        >
          {loading ? <Spinner size={12} label="Refreshing model calls" /> : <Icon name="refresh" size={13} />}
          Refresh
        </button>
      </header>
      <div className="panel__body">
        {error && list.length === 0 ? (
          <div className="callout callout--red" role="alert">
            <Icon name="alert-circle" size={15} />
            <div className="callout__grow">
              <strong>Could not load model calls.</strong>
              <p>{error}</p>
            </div>
            <button
              type="button"
              className="btn btn-xs btn-secondary"
              onClick={() => onRefresh()}
              disabled={loading}
            >
              <Icon name="refresh" size={12} />
              Retry
            </button>
          </div>
        ) : null}

        {!error && loading && list.length === 0 ? (
          <div className="loading-inline">
            <Spinner size={14} />
            Loading model calls…
          </div>
        ) : null}

        {!error && !loading && list.length === 0 ? (
          <p className="muted">
            No model calls yet. Run an AI action and its provider, tokens, latency and outcome will
            appear here.
          </p>
        ) : null}

        {error && list.length > 0 ? (
          <p className="inline-note inline-note--warn">
            Showing cached telemetry — refresh failed: {error}
          </p>
        ) : null}

        {totalCalls > list.length ? (
          <p className="inline-note">Showing the latest {list.length} of {totalCalls} calls.</p>
        ) : null}

        {list.length > 0 ? (
          <div className="table-scroll">
            <table className="data-table telemetry-table">
              <thead>
                <tr>
                  <th>Task</th>
                  <th>Provider / model</th>
                  <th>Tokens in / out</th>
                  <th>Latency</th>
                  <th>Outcome</th>
                </tr>
              </thead>
              <tbody>
                {list.map((call) => {
                  const isCurrentRun = Boolean(currentRunId) && call?.run_id === currentRunId;
                  return (
                    <tr key={call?.id || `${call?.task}-${call?.created_at}`} className={isCurrentRun ? "row--current" : ""}>
                      <td>
                        <span className="chip chip--slate">{formatTask(call?.task || "unknown")}</span>
                      </td>
                      <td>
                        <div className="cell-stack">
                          <span>{formatProvider(call?.provider || "—")}</span>
                          <span className="cell-sub">{call?.model || "—"}</span>
                        </div>
                      </td>
                      <td className="mono nowrap">
                        {call?.cached
                          ? "—"
                          : `${formatNumber(call?.input_tokens)} / ${formatNumber(call?.output_tokens)}`}
                      </td>
                      <td className="mono nowrap">
                        {call?.cached ? "—" : formatLatency(call?.latency_ms)}
                      </td>
                      <td>
                        <div className="cell-inline">
                          <span
                            className={`pill pill--${
                              call?.cached ? "blue" : toneForCallOutcome(call?.outcome)
                            }`}
                          >
                            {call?.cached ? "Cached" : humanize(call?.outcome || "unknown")}
                          </span>
                          {isCurrentRun ? <span className="cell-sub">this run</span> : null}
                        </div>
                        {call?.error ? (
                          <span className="cell-error" title={call.error}>
                            {truncate(call.error, 70)}
                          </span>
                        ) : null}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : null}
      </div>
    </article>
  );
}
