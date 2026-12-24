import Icon from "./Icon.jsx";
import {
  describeAiStatus,
  formatDateTime,
  formatFullDateTime,
  humanize,
  toneForRunStatus,
  truncate,
} from "../utils.js";

export default function Sidebar({
  open,
  view,
  currentRunId,
  runs,
  runsState,
  modelStatus,
  onNewRun,
  onSelectRun,
  onOpenSettings,
  onClose,
  onRetryRuns,
}) {
  const aiStatus = describeAiStatus(modelStatus);
  const hasRuns = Array.isArray(runs) && runs.length > 0;

  return (
    <aside className={`sidebar${open ? " sidebar--open" : ""}`} aria-label="Workspace navigation">
      <div className="sidebar__head">
        <div className="brand">
          <span className="brand__mark" aria-hidden="true">
            <Icon name="zap" size={18} strokeWidth={2} />
          </span>
          <div className="brand__text">
            <span className="brand__name">CodePilot AI</span>
            <span className="brand__tagline">Debug · patch · verify</span>
          </div>
        </div>
        <button
          type="button"
          className="icon-btn sidebar__close"
          onClick={onClose}
          aria-label="Close navigation"
        >
          <Icon name="x" size={18} />
        </button>
      </div>

      <button type="button" className="btn btn-primary sidebar__new" onClick={onNewRun}>
        <Icon name="plus" size={16} />
        New run
      </button>

      <div className="sidebar__section-head">
        <span>Recent runs</span>
        {hasRuns ? <span className="count-badge">{runs.length}</span> : null}
      </div>

      <div className="sidebar__runs">
        {runsState?.loading && !hasRuns ? (
          <div className="sidebar__skeletons" aria-label="Loading runs" role="status">
            <span className="skeleton skeleton--row" />
            <span className="skeleton skeleton--row" />
            <span className="skeleton skeleton--row" />
            <span className="skeleton skeleton--row" />
          </div>
        ) : null}

        {runsState?.error && !hasRuns ? (
          <div className="sidebar__error" role="alert">
            <span className="sidebar__error-title">
              <Icon name="alert-circle" size={14} /> Could not load runs
            </span>
            <span className="sidebar__error-detail">{runsState.error}</span>
            <button type="button" className="btn btn-xs btn-secondary" onClick={onRetryRuns}>
              <Icon name="refresh" size={12} />
              Retry
            </button>
          </div>
        ) : null}

        {!runsState?.loading && !runsState?.error && !hasRuns ? (
          <div className="sidebar__empty">
            <span className="sidebar__empty-icon">
              <Icon name="terminal" size={18} />
            </span>
            <p>No runs yet.</p>
            <span>Create your first run to see it here.</span>
          </div>
        ) : null}

        {runsState?.error && hasRuns ? (
          <p className="sidebar__warning">
            <Icon name="alert-triangle" size={13} /> Showing cached runs — refresh failed.
          </p>
        ) : null}

        {hasRuns ? (
          <ul className="run-list">
            {runs.map((run) => {
              const active = view === "run" && currentRunId === run.id;
              return (
                <li key={run.id}>
                  <button
                    type="button"
                    className={`run-item${active ? " run-item--active" : ""}`}
                    onClick={() => onSelectRun(run.id)}
                    aria-current={active ? "true" : undefined}
                    title={run.goal}
                  >
                    <span className="run-item__goal">{truncate(run.goal, 84)}</span>
                    <span className="run-item__meta">
                      <span className={`pill pill--${toneForRunStatus(run.status)}`}>
                        <span className="pill__dot" aria-hidden="true" />
                        {humanize(run.status)}
                      </span>
                      <time
                        className="run-item__time"
                        dateTime={run.created_at || undefined}
                        title={formatFullDateTime(run.created_at)}
                      >
                        {formatDateTime(run.created_at)}
                      </time>
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
        ) : null}
      </div>

      <div className="sidebar__foot">
        <div className={`ai-status ai-status--${aiStatus.tone}`} title={aiStatus.text}>
          <span className="ai-status__dot" aria-hidden="true" />
          <span className="ai-status__text">{aiStatus.text}</span>
        </div>
        <button type="button" className="btn btn-secondary sidebar__settings" onClick={onOpenSettings}>
          <Icon name="settings" size={15} />
          Settings
        </button>
      </div>
    </aside>
  );
}
