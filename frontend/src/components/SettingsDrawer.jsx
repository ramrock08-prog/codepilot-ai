import { useState } from "react";
import Icon from "./Icon.jsx";
import Spinner from "./Spinner.jsx";
import { DEFAULT_API_KEY } from "../api.js";
import { PROVIDER_OPTIONS, humanize } from "../utils.js";

function StatusPill({ tone, children }) {
  return <span className={`pill pill--${tone}`}>{children}</span>;
}

export default function SettingsDrawer({
  apiKey,
  modelStatus,
  policy,
  onClose,
  onSaveKey,
  onPolicyChange,
  onSavePolicy,
  onRetry,
}) {
  const [keyDraft, setKeyDraft] = useState(apiKey);
  const [showKey, setShowKey] = useState(false);
  const [keyError, setKeyError] = useState(null);

  const status = modelStatus?.data || null;
  const statusLoading = Boolean(modelStatus?.loading);
  const statusError = modelStatus?.error || null;

  const policyLoaded = Boolean(policy?.loaded);
  const policyBusy = Boolean(policy?.saving);
  const policyLoading = Boolean(policy?.loading);
  const externalAllowed = policy?.ai_policy === "external_allowed";
  const allowedProviders = Array.isArray(policy?.allowed_providers) ? policy.allowed_providers : [];
  const policyDisabled = policyBusy || policyLoading || !policyLoaded;

  const ollama = status?.providers?.ollama || null;
  const groq = status?.providers?.groq || null;
  const sandbox = status?.sandbox || null;
  const installedModels = Array.isArray(ollama?.installed_models) ? ollama.installed_models : [];
  const profileEntries =
    status?.profiles && typeof status.profiles === "object" ? Object.entries(status.profiles) : [];
  const sandboxLimits =
    sandbox?.limits && typeof sandbox.limits === "object" && !Array.isArray(sandbox.limits)
      ? Object.entries(sandbox.limits)
      : [];
  const sandboxFacts = sandbox
    ? [
        ["Backend", sandbox.backend],
        ["Tier", sandbox.tier],
        ["Runtime", sandbox.runtime],
        ["Image", sandbox.image],
        ["Network", sandbox.network],
      ].filter(([, value]) => value !== null && value !== undefined && value !== "")
    : [];
  const tenantAllowed = Array.isArray(status?.tenant?.allowed_providers)
    ? status.tenant.allowed_providers
    : [];

  function handleKeySubmit(event) {
    event.preventDefault();
    const trimmed = keyDraft.trim();
    if (!trimmed) {
      setKeyError(`Enter an API key. The development default is ${DEFAULT_API_KEY}.`);
      return;
    }
    setKeyError(null);
    onSaveKey(trimmed);
  }

  function toggleProvider(providerId, checked) {
    const next = checked
      ? Array.from(new Set([...allowedProviders, providerId]))
      : allowedProviders.filter((item) => item !== providerId);
    onPolicyChange({ ai_policy: policy.ai_policy, allowed_providers: next });
  }

  return (
    <div className="drawer-layer">
      <button
        type="button"
        className="drawer-backdrop"
        aria-label="Close settings"
        onClick={onClose}
      />
      <aside className="drawer" role="dialog" aria-modal="true" aria-labelledby="settings-title">
        <header className="drawer__head">
          <div>
            <h2 id="settings-title">Settings</h2>
            <p>API access, AI policy and runtime status</p>
          </div>
          <button type="button" className="icon-btn" onClick={onClose} aria-label="Close settings">
            <Icon name="x" size={18} />
          </button>
        </header>

        <div className="drawer__body">
          {/* ------------------------------------------------------ API key */}
          <section className="drawer-section" aria-labelledby="settings-key-title">
            <div className="drawer-section__head">
              <span className="drawer-section__icon">
                <Icon name="key" size={15} />
              </span>
              <div>
                <h3 id="settings-key-title">API key</h3>
                <p>Sent as Authorization: Bearer &lt;key&gt; on every request.</p>
              </div>
            </div>
            <form className="key-form" onSubmit={handleKeySubmit}>
              <label className="sr-only" htmlFor="settings-api-key">
                API key
              </label>
              <div className="key-form__row">
                <input
                  id="settings-api-key"
                  className="input mono"
                  type={showKey ? "text" : "password"}
                  value={keyDraft}
                  onChange={(event) => setKeyDraft(event.target.value)}
                  placeholder={DEFAULT_API_KEY}
                  autoComplete="off"
                  spellCheck="false"
                />
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={() => setShowKey((value) => !value)}
                >
                  {showKey ? "Hide" : "Show"}
                </button>
                <button type="submit" className="btn btn-primary btn-sm">
                  Save key
                </button>
              </div>
              <p className="field-hint">
                Stored only in this browser&apos;s localStorage. The development default is{" "}
                <code className="inline-code">{DEFAULT_API_KEY}</code>. Saving a key reloads the
                workspace.
              </p>
              {keyError ? (
                <div className="inline-error" role="alert">
                  <Icon name="alert-circle" size={14} />
                  <span>{keyError}</span>
                </div>
              ) : null}
            </form>
          </section>

          {/* --------------------------------------------------- AI policy */}
          <section className="drawer-section" aria-labelledby="settings-policy-title">
            <div className="drawer-section__head">
              <span className="drawer-section__icon">
                <Icon name="shield" size={15} />
              </span>
              <div>
                <h3 id="settings-policy-title">AI policy</h3>
                <p>Controls which providers may serve AI tasks for this workspace.</p>
              </div>
            </div>

            {policyLoading && !policyLoaded ? (
              <div className="loading-inline">
                <Spinner size={14} />
                Loading AI policy…
              </div>
            ) : null}

            {!policyLoaded && !policyLoading ? (
              <div className="callout callout--red" role="alert">
                <Icon name="alert-circle" size={15} />
                <div className="callout__grow">
                  <strong>Could not load AI policy.</strong>
                  {policy?.error ? <p>{policy.error}</p> : null}
                </div>
                <button type="button" className="btn btn-xs btn-secondary" onClick={onRetry}>
                  <Icon name="refresh" size={12} />
                  Retry
                </button>
              </div>
            ) : null}

            {policyLoaded ? (
              <>
                <div className="segmented" role="radiogroup" aria-label="AI policy">
                  <label
                    className={`segmented__option${
                      policy.ai_policy === "local_only" ? " segmented__option--active" : ""
                    }`}
                  >
                    <input
                      type="radio"
                      name="ai-policy"
                      value="local_only"
                      checked={policy.ai_policy === "local_only"}
                      onChange={() =>
                        onPolicyChange({
                          ai_policy: "local_only",
                          allowed_providers: allowedProviders,
                        })
                      }
                      disabled={policyDisabled}
                    />
                    <span className="segmented__body">
                      <span className="segmented__title">Local only</span>
                      <span className="segmented__sub">
                        Ollama on this host; external providers are blocked
                      </span>
                    </span>
                  </label>
                  <label
                    className={`segmented__option${
                      policy.ai_policy === "external_allowed" ? " segmented__option--active" : ""
                    }`}
                  >
                    <input
                      type="radio"
                      name="ai-policy"
                      value="external_allowed"
                      checked={policy.ai_policy === "external_allowed"}
                      onChange={() =>
                        onPolicyChange({
                          ai_policy: "external_allowed",
                          allowed_providers: allowedProviders,
                        })
                      }
                      disabled={policyDisabled}
                    />
                    <span className="segmented__body">
                      <span className="segmented__title">External allowed</span>
                      <span className="segmented__sub">
                        Permits allowlisted external providers such as Groq
                      </span>
                    </span>
                  </label>
                </div>

                <div className="provider-options">
                  <span className="provider-options__label">Allowed providers</span>
                  {PROVIDER_OPTIONS.map((provider) => {
                    const checked = allowedProviders.includes(provider.id);
                    const locked = provider.id !== "ollama" && !externalAllowed;
                    return (
                      <label
                        key={provider.id}
                        className={`check-option${locked ? " check-option--locked" : ""}`}
                      >
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={(event) => toggleProvider(provider.id, event.target.checked)}
                          disabled={policyDisabled || locked}
                        />
                        <span className="check-option__text">
                          <span className="check-option__label">{provider.label}</span>
                          <span className="check-option__note">{provider.note}</span>
                        </span>
                      </label>
                    );
                  })}
                </div>

                {policy?.error ? (
                  <div className="inline-error" role="alert">
                    <Icon name="alert-circle" size={14} />
                    <span>{policy.error}</span>
                  </div>
                ) : null}

                <div className="policy-actions">
                  <button
                    type="button"
                    className="btn btn-primary btn-sm"
                    onClick={() =>
                      onSavePolicy({
                        ai_policy: policy.ai_policy,
                        allowed_providers: allowedProviders,
                      })
                    }
                    disabled={policyDisabled}
                  >
                    {policyBusy ? (
                      <Spinner size={13} label="Saving AI policy" />
                    ) : (
                      <Icon name="check" size={14} />
                    )}
                    {policyBusy ? "Saving policy…" : "Save AI policy"}
                  </button>
                  <span className="policy-actions__note">
                    {externalAllowed
                      ? "External providers are used only when checked above and configured on the backend."
                      : "Local policy blocks external providers regardless of the allowlist."}
                  </span>
                </div>
              </>
            ) : null}
          </section>

          {/* ------------------------------------------------ model status */}
          <section className="drawer-section" aria-labelledby="settings-status-title">
            <div className="drawer-section__head drawer-section__head--row">
              <div className="drawer-section__head-group">
                <span className="drawer-section__icon">
                  <Icon name="cpu" size={15} />
                </span>
                <div>
                  <h3 id="settings-status-title">Model &amp; sandbox status</h3>
                  <p>Live view from the backend configuration.</p>
                </div>
              </div>
              <button
                type="button"
                className="btn btn-xs btn-secondary"
                onClick={onRetry}
                disabled={statusLoading || policyLoading || policyBusy}
              >
                {statusLoading || policyLoading ? (
                  <Spinner size={12} label="Refreshing status" />
                ) : (
                  <Icon name="refresh" size={12} />
                )}
                Refresh
              </button>
            </div>

            {statusLoading && !status ? (
              <div className="loading-inline">
                <Spinner size={14} />
                Checking providers and sandbox…
              </div>
            ) : null}

            {!status && !statusLoading ? (
              <div className="callout callout--red" role="alert">
                <Icon name="alert-circle" size={15} />
                <div className="callout__grow">
                  <strong>Could not load model status.</strong>
                  {statusError ? <p>{statusError}</p> : null}
                </div>
                <button type="button" className="btn btn-xs btn-secondary" onClick={onRetry}>
                  <Icon name="refresh" size={12} />
                  Retry
                </button>
              </div>
            ) : null}

            {status ? (
              <>
                {statusError ? (
                  <p className="inline-note inline-note--warn">
                    Showing last loaded status — refresh failed: {statusError}
                  </p>
                ) : null}

                <div className="status-summary">
                  <div className="status-summary__item">
                    <span className="status-summary__label">Active provider</span>
                    <StatusPill tone="blue">{status.active_provider || "unknown"}</StatusPill>
                  </div>
                  <div className="status-summary__item">
                    <span className="status-summary__label">Fallback provider</span>
                    <StatusPill tone="slate">{status.fallback_provider || "none"}</StatusPill>
                  </div>
                  <div className="status-summary__item">
                    <span className="status-summary__label">Tenant policy</span>
                    <StatusPill tone={status.tenant?.ai_policy === "external_allowed" ? "amber" : "violet"}>
                      {humanize(status.tenant?.ai_policy || "unknown")}
                    </StatusPill>
                  </div>
                  <div className="status-summary__item">
                    <span className="status-summary__label">Allowed providers</span>
                    <span className="status-summary__value">
                      {tenantAllowed.length > 0 ? tenantAllowed.join(", ") : "none"}
                    </span>
                  </div>
                </div>

                <div className="status-cards">
                  <div className="status-card">
                    <div className="status-card__head">
                      <span className="status-card__title">Ollama</span>
                      {ollama ? (
                        <div className="status-card__pills">
                          <StatusPill tone={ollama.reachable ? "green" : "red"}>
                            {ollama.reachable ? "Reachable" : "Unreachable"}
                          </StatusPill>
                          <StatusPill tone={ollama.model_installed ? "green" : "amber"}>
                            {ollama.model_installed ? "Model installed" : "Model missing"}
                          </StatusPill>
                        </div>
                      ) : null}
                    </div>
                    {ollama ? (
                      <dl className="kv-list">
                        <div className="kv-list__row">
                          <dt>Model</dt>
                          <dd>
                            <code className="inline-code">{ollama.model || "—"}</code>
                          </dd>
                        </div>
                        <div className="kv-list__row">
                          <dt>URL</dt>
                          <dd>
                            <code className="inline-code">{ollama.url || "—"}</code>
                          </dd>
                        </div>
                        <div className="kv-list__row">
                          <dt>Installed models</dt>
                          <dd>
                            {installedModels.length > 0 ? (
                              <span className="chips-row chips-row--tight">
                                {installedModels.slice(0, 10).map((model) => (
                                  <span key={model} className="chip chip--slate">
                                    {model}
                                  </span>
                                ))}
                                {installedModels.length > 10 ? (
                                  <span className="chip chip--slate">
                                    +{installedModels.length - 10} more
                                  </span>
                                ) : null}
                              </span>
                            ) : (
                              <span className="muted">None reported</span>
                            )}
                          </dd>
                        </div>
                      </dl>
                    ) : (
                      <p className="muted">No Ollama configuration reported.</p>
                    )}
                  </div>

                  <div className="status-card">
                    <div className="status-card__head">
                      <span className="status-card__title">Groq</span>
                      {groq ? (
                        <StatusPill tone={groq.configured ? "green" : "slate"}>
                          {groq.configured ? "Configured" : "Not configured"}
                        </StatusPill>
                      ) : null}
                    </div>
                    {groq ? (
                      <>
                        <dl className="kv-list">
                          <div className="kv-list__row">
                            <dt>Model</dt>
                            <dd>
                              <code className="inline-code">{groq.model || "—"}</code>
                            </dd>
                          </div>
                        </dl>
                        {groq.note ? <p className="status-card__note">{groq.note}</p> : null}
                      </>
                    ) : (
                      <p className="muted">No Groq configuration reported.</p>
                    )}
                  </div>
                </div>

                <div className="status-card status-card--sandbox">
                  <div className="status-card__head">
                    <span className="status-card__title">Sandbox</span>
                    {sandbox?.backend ? (
                      <StatusPill tone={sandbox.backend === "docker" ? "green" : "amber"}>
                        {sandbox.backend}
                      </StatusPill>
                    ) : null}
                  </div>
                  {sandbox ? (
                    <dl className="kv-list kv-list--grid">
                      {sandboxFacts.map(([label, value]) => (
                        <div key={label} className="kv-list__row">
                          <dt>{label}</dt>
                          <dd>
                            <code className="inline-code">{String(value)}</code>
                          </dd>
                        </div>
                      ))}
                      {sandboxLimits.map(([label, value]) => (
                        <div key={label} className="kv-list__row">
                          <dt>{humanize(label)}</dt>
                          <dd>
                            <code className="inline-code">
                              {typeof value === "object" && value !== null
                                ? JSON.stringify(value)
                                : String(value)}
                            </code>
                          </dd>
                        </div>
                      ))}
                    </dl>
                  ) : (
                    <p className="muted">No sandbox information reported.</p>
                  )}
                </div>

                {profileEntries.length > 0 ? (
                  <div className="status-card">
                    <div className="status-card__head">
                      <span className="status-card__title">Task routing profiles</span>
                    </div>
                    <div className="profile-list">
                      {profileEntries.map(([task, steps]) => (
                        <div key={task} className="profile-row">
                          <span className="profile-row__task">{humanize(task)}</span>
                          <span className="profile-row__steps">
                            {Array.isArray(steps) && steps.length > 0
                              ? steps
                                  .map((step) => `${step?.provider || "?"}:${step?.model || "?"}`)
                                  .join(" → ")
                              : "—"}
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                ) : null}
              </>
            ) : null}
          </section>
        </div>
      </aside>
    </div>
  );
}
