// Shared formatting, selectors and payload builders for the CodePilot AI UI.

export const DEMO_GOAL = "Fix gcd so gcd(35, 21) returns 7";

export const DEMO_SOURCE = `def gcd(a, b):
    if b == 0:
        return a
    return gcd(a % b, b)`;

export const DEMO_TESTS = `def test_gcd():
    assert solution.gcd(35, 21) == 7

def test_gcd_zero():
    assert solution.gcd(7, 0) == 7`;

export const PROVIDER_OPTIONS = [
  {
    id: "ollama",
    label: "Ollama",
    note: "Local runtime · always permitted by policy",
  },
  {
    id: "groq",
    label: "Groq",
    note: "External provider · requires External allowed + allowlist",
  },
];

/* ------------------------------------------------------------------ dates */

function toDate(value) {
  if (!value) return null;
  if (value instanceof Date) return Number.isNaN(value.getTime()) ? null : value;
  const text = String(value);
  // The backend stores UTC. Timestamps without an explicit offset are treated as UTC.
  const hasZone = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(text);
  const date = new Date(hasZone ? text : `${text}Z`);
  return Number.isNaN(date.getTime()) ? null : date;
}

const DATE_TIME_FORMATTER = new Intl.DateTimeFormat(undefined, {
  month: "short",
  day: "numeric",
  hour: "2-digit",
  minute: "2-digit",
});
const TIME_FORMATTER = new Intl.DateTimeFormat(undefined, {
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
});
const FULL_FORMATTER = new Intl.DateTimeFormat(undefined, {
  dateStyle: "medium",
  timeStyle: "medium",
});
const NUMBER_FORMATTER = new Intl.NumberFormat(undefined);

export function formatDateTime(value) {
  const date = toDate(value);
  return date ? DATE_TIME_FORMATTER.format(date) : "—";
}

export function formatTime(value) {
  const date = toDate(value);
  return date ? TIME_FORMATTER.format(date) : "—";
}

export function formatFullDateTime(value) {
  const date = toDate(value);
  return date ? FULL_FORMATTER.format(date) : "—";
}

/* ---------------------------------------------------------------- numbers */

export function formatNumber(value) {
  if (value === null || value === undefined || value === "") return "—";
  const numeric = Number(value);
  if (Number.isNaN(numeric)) return String(value);
  return NUMBER_FORMATTER.format(numeric);
}

export function formatSeconds(value) {
  if (value === null || value === undefined || value === "") return "—";
  const numeric = Number(value);
  if (Number.isNaN(numeric)) return String(value);
  return `${numeric.toFixed(2)} s`;
}

export function formatLatency(value) {
  if (value === null || value === undefined || value === "") return "—";
  const numeric = Number(value);
  if (Number.isNaN(numeric)) return String(value);
  if (numeric >= 1000) return `${(numeric / 1000).toFixed(2)} s`;
  return `${Math.round(numeric)} ms`;
}

export function formatCost(value) {
  if (value === null || value === undefined || value === "") return "—";
  const numeric = Number(value);
  if (Number.isNaN(numeric)) return String(value);
  if (numeric === 0) return "$0";
  return `$${numeric.toFixed(6)}`;
}

export function formatConfidence(confidence) {
  if (confidence === null || confidence === undefined || confidence === "") return "n/a";
  if (typeof confidence === "number") {
    if (Number.isNaN(confidence)) return "n/a";
    const percent = confidence <= 1 ? confidence * 100 : confidence;
    return `${Math.round(percent)}%`;
  }
  return humanize(confidence);
}

/* ------------------------------------------------------------------ labels */

export function humanize(value) {
  if (value === null || value === undefined || value === "") return "—";
  const text = String(value).replace(/[_-]+/g, " ").trim();
  if (!text) return "—";
  return text.charAt(0).toUpperCase() + text.slice(1);
}

export function truncate(value, max = 80) {
  const text = value === null || value === undefined ? "" : String(value);
  if (text.length <= max) return text;
  return `${text.slice(0, Math.max(1, max - 1))}…`;
}

export function shortId(value) {
  if (!value) return "—";
  const text = String(value);
  return text.length > 8 ? text.slice(0, 8) : text;
}

/* ---------------------------------------------------------- display labels */

const PROVIDER_LABELS = {
  ollama: "Ollama",
  gemini: "Gemini",
  groq: "Groq",
};

const BACKEND_LABELS = {
  docker: "Docker",
  paizaio: "PaizaIO",
  wandbox: "Wandbox",
};

const TASK_LABELS = {
  rca: "Root cause",
  repair: "Patch repair",
  test_gen: "Test generation",
  review: "Code review",
  solve: "Auto-fix",
  explain: "Explanation",
};

const STAGE_LABELS = {
  rca: "Root cause analyzed",
  patch_proposed: "Patch proposed",
  tests_generated: "Tests generated",
  "verification:verified": "Patch verified",
  "verification:partial": "Partially verified",
  "verification:failed": "Verification failed",
  "verification:unverified": "Awaiting verification",
  "executed:passed": "Code executed",
  "executed:failed": "Execution failed",
  "executed:error": "Execution error",
  "executed:timeout": "Execution timed out",
  "executed:ambiguous": "Execution finished",
};

export function formatProvider(value) {
  const key = String(value || "").toLowerCase();
  return PROVIDER_LABELS[key] || humanize(value || "Unknown");
}

export function formatBackend(value) {
  const key = String(value || "").toLowerCase();
  return BACKEND_LABELS[key] || humanize(value || "Unknown");
}

export function formatTask(value) {
  const key = String(value || "").toLowerCase();
  return TASK_LABELS[key] || humanize(value || "Unknown");
}

export function stageLabel(stage) {
  if (!stage) return "Not started";
  const text = String(stage);
  if (STAGE_LABELS[text]) return STAGE_LABELS[text];
  if (text.startsWith("executed:")) return "Code executed";
  return humanize(text.replace(/:/g, " "));
}

/* ------------------------------------------------------------------- tones */

export function toneForRunStatus(status) {
  switch (status) {
    case "running":
      return "blue";
    case "awaiting_approval":
      return "amber";
    case "succeeded":
      return "green";
    case "failed":
      return "red";
    case "cancelled":
      return "slate";
    case "queued":
    default:
      return "slate";
  }
}

export function toneForExecutionVerdict(verdict) {
  switch (verdict) {
    case "passed":
      return "green";
    case "failed":
    case "error":
      return "red";
    case "timeout":
    case "ambiguous":
      return "amber";
    default:
      return "slate";
  }
}

export function executionVerdict(execution) {
  if (!execution) return "unknown";
  if (execution.verdict) return execution.verdict;
  if (execution.timed_out) return "timeout";
  if (execution.sandbox_available === false) return "error";
  if (execution.exit_code === 0 && !execution.tests_failed) return "passed";
  return "failed";
}

export function toneForVerificationVerdict(verdict) {
  switch (verdict) {
    case "verified":
      return "green";
    case "partial":
      return "amber";
    case "failed":
      return "red";
    case "unverified":
    default:
      return "slate";
  }
}

export function iconForVerificationVerdict(verdict) {
  switch (verdict) {
    case "verified":
      return "shield-check";
    case "partial":
      return "alert-triangle";
    case "failed":
      return "x-circle";
    default:
      return "minus-circle";
  }
}

export function toneForRisk(risk) {
  switch (String(risk || "").toLowerCase()) {
    case "low":
      return "green";
    case "medium":
    case "moderate":
      return "amber";
    case "high":
    case "critical":
      return "red";
    default:
      return "slate";
  }
}

export function toneForSeverity(severity) {
  switch (String(severity || "").toLowerCase()) {
    case "critical":
    case "high":
      return "red";
    case "medium":
    case "moderate":
      return "amber";
    case "low":
      return "green";
    case "info":
    case "informational":
      return "blue";
    default:
      return "slate";
  }
}

export function toneForCheckStatus(status) {
  switch (status) {
    case "passed":
      return "green";
    case "failed":
      return "red";
    case "error":
      return "amber";
    case "skipped":
    default:
      return "slate";
  }
}

export function toneForCallOutcome(outcome) {
  switch (String(outcome || "").toLowerCase()) {
    case "ok":
    case "success":
    case "succeeded":
    case "cached":
      return "green";
    case "blocked":
    case "skipped":
      return "amber";
    case "error":
    case "failed":
    case "timeout":
    case "budget_exceeded":
      return "red";
    default:
      return "slate";
  }
}

export function toneForConfidence(confidence) {
  if (confidence === null || confidence === undefined || confidence === "") return "slate";
  if (typeof confidence === "number") {
    if (Number.isNaN(confidence)) return "slate";
    const normalized = confidence <= 1 ? confidence : confidence / 100;
    if (normalized >= 0.75) return "green";
    if (normalized >= 0.5) return "amber";
    return "red";
  }
  switch (String(confidence).toLowerCase()) {
    case "high":
      return "green";
    case "medium":
    case "moderate":
      return "amber";
    case "low":
      return "red";
    default:
      return "slate";
  }
}

export function toneForBool(value, trueTone = "green", falseTone = "slate") {
  return value ? trueTone : falseTone;
}

/* -------------------------------------------------------------- artifacts */

export function latestArtifact(artifacts, kind) {
  if (!Array.isArray(artifacts)) return null;
  let latest = null;
  let latestTime = Number.NEGATIVE_INFINITY;
  for (const artifact of artifacts) {
    if (!artifact || artifact.kind !== kind) continue;
    const date = toDate(artifact.created_at);
    const time = date ? date.getTime() : Number.NEGATIVE_INFINITY;
    // Later list entries win when timestamps are equal or missing.
    if (!latest || time >= latestTime) {
      latest = artifact;
      latestTime = time;
    }
  }
  return latest;
}

export function summarizePayload(payload) {
  if (payload === null || payload === undefined) return "";
  if (typeof payload !== "object" || Array.isArray(payload)) return compactValue(payload);
  return Object.entries(payload)
    .filter(([, value]) => value !== null && value !== undefined && value !== "")
    .slice(0, 6)
    .map(([key, value]) => `${key}=${compactValue(value)}`)
    .join(" · ");
}

function executionEventSummary(payload) {
  const parts = [];
  if (payload.tests_run != null) {
    parts.push(`${payload.tests_passed ?? 0}/${payload.tests_run} tests passed`);
  }
  if (payload.exit_code != null) parts.push(`exit code ${payload.exit_code}`);
  if (payload.backend) parts.push(formatBackend(payload.backend));
  if (parts.length === 0 && payload.reason) parts.push(truncate(payload.reason, 110));
  return parts.join(" · ");
}

// Human-readable label + summary for an audit event. Raw event names and
// payload keys stay available in the DOM title for debugging.
export function eventDisplay(event) {
  const type = String(event?.event_type || "");
  const payload =
    event?.payload && typeof event.payload === "object" && !Array.isArray(event.payload)
      ? event.payload
      : {};

  switch (type) {
    case "run.queued":
      return { title: "Run queued", summary: payload.goal ? `Goal: ${truncate(payload.goal, 110)}` : "" };
    case "run.running":
      return {
        title:
          payload.reason === "sandbox_execution_started" ? "Code execution started" : "Run started",
        summary: "",
      };
    case "run.failed": {
      const reason = String(payload.reason || "");
      const reasons = {
        verdict_failed: "Tests did not pass",
        verdict_error: "Execution error",
        verdict_timeout: "Execution timed out",
        verdict_ambiguous: "Result was ambiguous",
        solve_failed: "No verified patch found",
        solve_partial: "Patch only partially verified",
        verification_failed: "Patch did not pass verification",
        sandbox_timed_out: "Sandbox execution timed out",
      };
      return {
        title: "Run failed",
        summary: reasons[reason] || (reason ? humanize(reason.replace(/_/g, " ")) : ""),
      };
    }
    case "run.succeeded":
      return { title: "Run succeeded", summary: "" };
    case "run.cancelled":
      return { title: "Run cancelled", summary: "" };
    case "verdict.passed":
      return { title: "Execution passed", summary: executionEventSummary(payload) };
    case "verdict.failed":
      return { title: "Execution failed", summary: executionEventSummary(payload) };
    case "verdict.timeout":
      return { title: "Execution timed out", summary: executionEventSummary(payload) };
    case "verdict.error":
      return { title: "Execution error", summary: executionEventSummary(payload) };
    case "verdict.ambiguous":
      return { title: "Execution finished with warnings", summary: executionEventSummary(payload) };
    case "verification.verified":
      return { title: "Patch verified", summary: payload.summary || "" };
    case "verification.partial":
      return { title: "Patch partially verified", summary: payload.summary || "" };
    case "verification.failed":
      return { title: "Verification failed", summary: payload.summary || "" };
    case "verification.unverified":
      return { title: "Patch unverified", summary: payload.summary || "" };
    case "ai.rca":
      return {
        title: "Root-cause analysis completed",
        summary: payload.root_cause ? truncate(payload.root_cause, 130) : "",
      };
    case "ai.patch":
      return {
        title: "Patch proposed",
        summary:
          Array.isArray(payload.changes) && payload.changes.length
            ? truncate(payload.changes.join("; "), 130)
            : payload.risk
              ? `Risk: ${humanize(payload.risk)}`
              : "",
      };
    case "ai.tests":
      return {
        title: "Tests generated",
        summary: payload.count ? `${payload.count} generated test${payload.count === 1 ? "" : "s"}` : "",
      };
    case "ai.review":
      return {
        title: "Patch reviewed",
        summary: payload.risk ? `Risk: ${humanize(payload.risk)}` : "",
      };
    case "security.scan":
      return {
        title: "Security scan completed",
        summary: `${payload.finding_count ?? 0} finding${payload.finding_count === 1 ? "" : "s"} · ${payload.high_severity_count ?? 0} high severity`,
      };
    default:
      return { title: humanize(type || "Event"), summary: summarizePayload(payload) };
  }
}

function compactValue(value) {
  if (value === null || value === undefined) return "null";
  if (typeof value === "string") return value.length > 64 ? `${value.slice(0, 61)}…` : value;
  if (typeof value === "number" || typeof value === "boolean") return String(value);
  if (Array.isArray(value)) {
    if (value.every((item) => item === null || ["string", "number", "boolean"].includes(typeof item))) {
      return truncate(value.map((item) => compactValue(item)).join(", "), 64);
    }
    return `${value.length} item${value.length === 1 ? "" : "s"}`;
  }
  let json;
  try {
    json = JSON.stringify(value);
  } catch {
    json = "[object]";
  }
  return truncate(json || "", 64);
}

// Split unified diff text into lines, recovering old artifacts where a missing
// trailing newline concatenated a "-" line and the following "+" line.
export function normalizeDiffLines(diff) {
  if (typeof diff !== "string" || !diff) return [];
  const out = [];
  for (const rawLine of diff.replace(/\n+$/, "").split("\n")) {
    if (rawLine.startsWith("-") && !rawLine.startsWith("---")) {
      const re = /\+(?=\s{2,}|\t|(?:def|class|import|from|return|if|for|while)\s)/g;
      let match;
      let splitIndex = -1;
      while ((match = re.exec(rawLine))) splitIndex = match.index;
      if (splitIndex > 0) {
        out.push(rawLine.slice(0, splitIndex));
        out.push(rawLine.slice(splitIndex));
        continue;
      }
    }
    out.push(rawLine);
  }
  return out;
}

export function diffStats(diff) {
  if (typeof diff !== "string" || !diff) return { added: 0, removed: 0 };
  let added = 0;
  let removed = 0;
  for (const line of normalizeDiffLines(diff)) {
    if (line.startsWith("+++") || line.startsWith("---")) continue;
    if (line.startsWith("+")) added += 1;
    else if (line.startsWith("-")) removed += 1;
  }
  return { added, removed };
}

export function diffLineClass(line) {
  if (line.startsWith("+++") || line.startsWith("---")) return "diff-line--meta";
  if (line.startsWith("@@")) return "diff-line--hunk";
  if (line.startsWith("+")) return "diff-line--add";
  if (line.startsWith("-")) return "diff-line--del";
  return "";
}

export function checkCountChips(check) {
  const data = check && check.data && typeof check.data === "object" ? check.data : {};
  const chips = [];
  if (check?.level === "L1") {
    const patched = data.patched || {};
    const baseline = data.baseline || {};
    if (patched.tests_run != null) {
      chips.push(`patched ${patched.tests_passed ?? 0}/${patched.tests_run} passed`);
    }
    if (baseline.tests_run != null) {
      chips.push(`baseline ${baseline.tests_passed ?? 0}/${baseline.tests_run} passed`);
    }
  } else if (check?.level === "L2") {
    if (data.baseline_failed != null) chips.push(`baseline failed: ${data.baseline_failed}`);
    if (data.patched_failed != null) chips.push(`patched failed: ${data.patched_failed}`);
  } else if (check?.level === "L3") {
    const result = data.result || {};
    if (result.tests_run != null) {
      chips.push(`${result.tests_passed ?? 0}/${result.tests_run} generated tests passed`);
    }
  } else if (check?.level === "L4") {
    const original = data.original || {};
    const patched = data.patched || {};
    if (original.high_severity_count != null || patched.high_severity_count != null) {
      chips.push(
        `high severity: ${original.high_severity_count ?? 0} → ${patched.high_severity_count ?? 0}`,
      );
    }
  }
  return chips;
}

/* ------------------------------------------------------------ AI status */

export function describeAiStatus(modelStatus) {
  if (!modelStatus || modelStatus.loading) {
    return { tone: "slate", text: "Checking AI status…" };
  }
  if (modelStatus.error || !modelStatus.data) {
    return { tone: "red", text: "AI status unavailable" };
  }
  const data = modelStatus.data;
  const activeRaw = data.active_provider || "unknown";
  const active = formatProvider(activeRaw);
  const policy = formatPolicy(data.tenant?.ai_policy || "local_only");
  const ollama = data.providers?.ollama || {};
  if (activeRaw === "ollama") {
    if (!ollama.reachable) {
      return { tone: "red", text: `${active} offline · ${policy}` };
    }
    if (!ollama.model_installed) {
      return { tone: "amber", text: `${active} model missing · ${policy}` };
    }
    return { tone: "green", text: `${active} ready · ${policy}` };
  }
  return { tone: "blue", text: `${active} · ${policy}` };
}

export function formatPolicy(policy) {
  switch (String(policy || "").toLowerCase()) {
    case "local_only":
      return "Local only";
    case "external_allowed":
      return "External allowed";
    default:
      return humanize(policy || "Unknown");
  }
}

/* ------------------------------------------------ action request payloads */

// Verify the editor's working copy when it differs from the original run code;
// otherwise let the backend verify its latest patch artifact. Generated tests
// are omitted on purpose so the backend uses the latest tests artifact for L3.
export function buildVerifyPayload(state) {
  const sourceCode = state?.sourceCode ?? "";
  const testCode = state?.testCode ?? "";
  const original = state?.run?.source_code ?? "";
  const latestPatch = latestArtifact(state?.artifacts, "patch");
  const payload = {};

  if (!(sourceCode === original && latestPatch)) {
    if (sourceCode.trim()) payload.patched_code = sourceCode;
  }

  const originalTests = state?.run?.test_code ?? "";
  if (testCode !== originalTests) payload.test_code = testCode;

  return payload;
}

// Scan the editor content when it differs from the original run code; otherwise
// let the backend scan its latest patch artifact (or the original source).
export function buildSecurityPayload(state) {
  const sourceCode = state?.sourceCode ?? "";
  const original = state?.run?.source_code ?? "";
  const latestPatch = latestArtifact(state?.artifacts, "patch");
  if (sourceCode === original && latestPatch) return {};
  return sourceCode.trim() ? { code: sourceCode } : {};
}
