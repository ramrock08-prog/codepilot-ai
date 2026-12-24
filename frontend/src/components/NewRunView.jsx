import { useState } from "react";
import CodeEditor from "./CodeEditor.jsx";
import Icon from "./Icon.jsx";
import Spinner from "./Spinner.jsx";
import { DEMO_GOAL, DEMO_SOURCE, DEMO_TESTS } from "../utils.js";

export default function NewRunView({
  projects,
  projectsState,
  projectId,
  onProjectChange,
  onReloadProjects,
  onCreate,
}) {
  const [goal, setGoal] = useState(DEMO_GOAL);
  const [sourceCode, setSourceCode] = useState(DEMO_SOURCE);
  const [testCode, setTestCode] = useState(DEMO_TESTS);
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState(null);

  const hasProjects = Array.isArray(projects) && projects.length > 0;
  const canSubmit = !submitting && !projectsState.loading && hasProjects;

  async function handleSubmit(event) {
    event.preventDefault();
    if (submitting) return;
    setFormError(null);

    if (!projectId) {
      setFormError("Select a project before creating a run.");
      return;
    }
    if (!goal.trim()) {
      setFormError("Describe the goal for this run, for example: Fix gcd so gcd(35, 21) returns 7.");
      return;
    }
    if (!sourceCode.trim()) {
      setFormError("Source code is required — add the Python program you want CodePilot to debug.");
      return;
    }

    setSubmitting(true);
    try {
      await onCreate({
        projectId,
        goal: goal.trim(),
        sourceCode,
        testCode,
      });
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="view new-run">
      <header className="view-hero">
        <span className="eyebrow">
          <Icon name="sparkles" size={13} />
          New debugging session
        </span>
        <h1>Describe the bug. Ship the verified fix.</h1>
        <p className="view-hero__lead">
          CodePilot executes your Python in a sandbox, traces the failure, proposes a patch, writes
          regression tests and proves the fix with evidence-backed checks.
        </p>
        <ol className="hero-steps" aria-label="How a run works">
          <li>
            <span className="hero-steps__num">1</span>
            Create the run
          </li>
          <li>
            <span className="hero-steps__num">2</span>
            Execute in the sandbox
          </li>
          <li>
            <span className="hero-steps__num">3</span>
            Analyze, patch &amp; verify
          </li>
        </ol>
      </header>

      <form className="card new-run__form" onSubmit={handleSubmit} noValidate>
        <div className="new-run__top">
          <div className="field new-run__project">
            <div className="field__label-row">
              <label htmlFor="new-run-project">Project</label>
              <button
                type="button"
                className="link-btn"
                onClick={onReloadProjects}
                disabled={projectsState.loading}
              >
                {projectsState.loading ? (
                  <Spinner size={11} label="Refreshing projects" />
                ) : (
                  <Icon name="refresh" size={12} />
                )}
                Refresh
              </button>
            </div>

            {projectsState.loading && !hasProjects ? (
              <div className="field__loading">
                <Spinner size={14} />
                Loading projects…
              </div>
            ) : null}

            {!projectsState.loading && projectsState.error && !hasProjects ? (
              <div className="inline-error" role="alert">
                <Icon name="alert-circle" size={14} />
                <span>{projectsState.error}</span>
              </div>
            ) : null}

            {!projectsState.loading && !projectsState.error && !hasProjects ? (
              <div className="inline-note">No projects available yet.</div>
            ) : null}

            {hasProjects ? (
              <>
                <select
                  id="new-run-project"
                  className="input"
                  value={projectId}
                  onChange={(event) => onProjectChange(event.target.value)}
                  disabled={submitting}
                >
                  {projects.map((project) => (
                    <option key={project.id} value={project.id}>
                      {project.name}
                      {project.slug ? ` (${project.slug})` : ""}
                    </option>
                  ))}
                </select>
                {projectsState.error ? (
                  <span className="field-hint field-hint--warn">
                    Showing cached projects — refresh failed: {projectsState.error}
                  </span>
                ) : null}
              </>
            ) : null}
          </div>

          <div className="field new-run__goal">
            <label htmlFor="new-run-goal">Goal</label>
            <input
              id="new-run-goal"
              className="input"
              type="text"
              value={goal}
              onChange={(event) => setGoal(event.target.value)}
              placeholder="e.g. Fix gcd so gcd(35, 21) returns 7"
              maxLength={2000}
              autoComplete="off"
              disabled={submitting}
            />
            <span className="field-hint">
              What should be true when the code is fixed? Mention the expected behaviour or failing
              case.
            </span>
          </div>
        </div>

        <div className="new-run__editors">
          <CodeEditor
            label="Source code"
            hint="solution.py"
            value={sourceCode}
            onChange={setSourceCode}
            readOnly={submitting}
            placeholder="Paste the Python code under test…"
          />
          <CodeEditor
            label="Tests"
            hint="plain assert functions using `solution`"
            value={testCode}
            onChange={setTestCode}
            readOnly={submitting}
            placeholder="Define test_* functions that call solution.<fn>(…)"
          />
        </div>

        {formError ? (
          <div className="inline-error" role="alert">
            <Icon name="alert-circle" size={15} />
            <span>{formError}</span>
          </div>
        ) : null}

        <div className="new-run__actions">
          <button type="submit" className="btn btn-primary btn-lg" disabled={!canSubmit}>
            {submitting ? (
              <>
                <Spinner size={15} label="Creating run and executing" />
                Creating run &amp; executing…
              </>
            ) : (
              <>
                <Icon name="play" size={15} />
                Create run &amp; execute
              </>
            )}
          </button>
          <span className="new-run__note" role="status">
            {submitting
              ? "Running your code and tests in the sandbox — this can take a few seconds."
              : "The run is saved first, then your source and tests execute in the sandbox."}
          </span>
        </div>
      </form>
    </div>
  );
}
