// Rules view: a model's policy rules and a form to create, edit and delete them.

import { useEffect, useState } from "react";
import { api, sendJson, fmtTime } from "./api.js";
import { SeverityBadge } from "./components.jsx";

// Symbols for the rule comparators.
const CMP = { gt: ">", gte: "≥", lt: "<", lte: "≤" };
// Form fields, in the order they appear.
const FIELD_IDS = ["name", "metric", "target", "comparator", "threshold", "persistence", "severity", "rationale"];
// Empty form values.
const BLANK = {
  name: "", metric: "", target: "", comparator: "gt",
  threshold: "", persistence: "", severity: "", rationale: "",
};
// Help texts shown with the form fields.
const HINTS = {
  psi: "Population Stability Index. The conventional guide levels are 0.10 (moderate) and 0.25 (significant).",
  ks: "Kolmogorov–Smirnov statistic of the score distribution, between 0 and 1.",
  dpd: "Demographic parity difference between groups, between 0 and 1. A per-model threshold; an alert is a signal for human review.",
};

// Starting points to edit, not calibrated values: each model needs limits set on its own data.
function startingValues(metric, targets, modelType) {
  const first = targets.find((t) => t.metric === metric);
  const base = { metric, target: first ? first.target : "", comparator: "gt" };
  if (metric === "psi") return { ...base, threshold: "0.25", persistence: "3", severity: "warning" };
  if (metric === "ks") return { ...base, threshold: "0.2", persistence: "3", severity: "warning" };
  return { ...base, threshold: "0.1", persistence: "2", severity: modelType === "credit" ? "critical" : "warning" };
}

// One labelled form field with its hint and error text.
function Field({ field, label, hint, error, wide, children }) {
  return (
    <div className={wide ? "field wide" : "field"}>
      <label htmlFor={`rule-${field}`}>{label}</label>
      {children}
      {hint && <p id={`rule-${field}-hint`} className="hint">{hint}</p>}
      {error && <p id={`rule-${field}-err`} className="error"><span aria-hidden="true">▲ </span>{error}</p>}
    </div>
  );
}

// Rules for one model.
export default function RulesView({ modelId, model, reviewer }) {
  const [rules, setRules] = useState([]);
  const [targets, setTargets] = useState([]);
  const [form, setForm] = useState(BLANK);
  const [errors, setErrors] = useState({});
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [confirmId, setConfirmId] = useState(null);
  const [tick, setTick] = useState(0);
  const modelType = model ? model.model_type : undefined;

  useEffect(() => {
    if (!modelId) { setRules([]); setTargets([]); return undefined; }
    let cancelled = false;
    Promise.all([
      api(`/api/v1/models/${modelId}/rules`),
      api(`/api/v1/models/${modelId}/metrics/targets`),
    ])
      .then(([r, t]) => { if (!cancelled) { setRules(r); setTargets(t); } })
      .catch((e) => { if (!cancelled) setMessage(`Could not load rules. ${e.message}`); });
    return () => { cancelled = true; };
  }, [modelId, tick]);

  const metrics = [...new Set(targets.map((t) => t.metric))];
  const targetsOfMetric = targets.filter((t) => t.metric === form.metric).map((t) => t.target);

  useEffect(() => {
    const ms = [...new Set(targets.map((t) => t.metric))];
    const metric = ms.includes("psi") ? "psi" : ms[0];
    setForm({ ...BLANK, ...(metric ? startingValues(metric, targets, modelType) : {}) });
    setErrors({});
  }, [modelId, targets.length, modelType]);

  const setField = (name, value) => setForm((f) => ({ ...f, [name]: value }));
  const aria = (field, hint) => {
    const ids = [];
    if (hint) ids.push(`rule-${field}-hint`);
    if (errors[field]) ids.push(`rule-${field}-err`);
    return {
      "aria-invalid": errors[field] ? "true" : undefined,
      "aria-describedby": ids.join(" ") || undefined,
    };
  };
  const focusField = (field) => document.getElementById(`rule-${field}`)?.focus();

  const submit = async (event) => {
    event.preventDefault();
    setMessage("");
    if (!reviewer.trim()) {
      setErrors({ _form: "Enter your name in the Model section first: it is recorded as the rule's creator." });
      document.getElementById("reviewer")?.focus();
      return;
    }
    const found = {};
    const threshold = Number(form.threshold);
    const persistence = Number(form.persistence);
    if (!form.name.trim()) found.name = "Enter a name for the rule.";
    if (!form.metric) found.metric = "No metrics are stored for this model yet. Compute them in the Metrics tab first.";
    else if (!form.target) found.target = "Choose a target.";
    if (form.threshold === "" || !Number.isFinite(threshold) || threshold < 0) found.threshold = "Enter a threshold of 0 or more.";
    else if (form.metric !== "psi" && threshold > 1) found.threshold = "For this metric the threshold must be 1 or less.";
    if (!Number.isInteger(persistence) || persistence < 1) found.persistence = "Enter a whole number of 1 or more.";
    if (!form.severity) found.severity = "Choose a severity.";
    if (form.rationale.trim().length < 10) found.rationale = "Explain why this rule exists, in at least 10 characters.";
    const firstBad = FIELD_IDS.find((f) => found[f]);
    if (firstBad) { setErrors(found); focusField(firstBad); return; }

    setBusy(true);
    try {
      const created = await sendJson(`/api/v1/models/${modelId}/rules`, "POST", {
        name: form.name.trim(), metric: form.metric, target: form.target,
        comparator: form.comparator, threshold, persistence, severity: form.severity,
        created_by: reviewer.trim(), rationale: form.rationale.trim(),
      });
      setMessage(`Rule "${created.name}" created and written to the audit log. Use "Evaluate rules now" to check it against the stored metrics.`);
      setForm((f) => ({ ...f, name: "", rationale: "" }));
      setErrors({});
      setTick((t) => t + 1);
      requestAnimationFrame(() => document.getElementById("rules-status")?.focus());
    } catch (e) {
      const mapped = {};
      FIELD_IDS.forEach((f) => { if (e.fields && e.fields[f]) mapped[f] = e.fields[f]; });
      if (Object.keys(mapped).length === 0) mapped._form = `Could not create the rule. ${e.message}`;
      setErrors(mapped);
      const bad = FIELD_IDS.find((f) => mapped[f]);
      if (bad) focusField(bad);
    } finally {
      setBusy(false);
    }
  };

  const toggle = async (rule) => {
    setBusy(true); setMessage("");
    try {
      await sendJson(`/api/v1/rules/${rule.rule_id}`, "PATCH", { enabled: !rule.enabled });
      setMessage(`Rule "${rule.name}" ${rule.enabled ? "disabled" : "enabled"}. The change is in the audit log.`);
      setTick((t) => t + 1);
    } catch (e) {
      setMessage(`Could not change the rule. ${e.message}`);
    } finally {
      setBusy(false);
    }
  };

  const remove = async (rule) => {
    setBusy(true); setMessage("");
    try {
      await api(`/api/v1/rules/${rule.rule_id}`, { method: "DELETE" });
      setMessage(`Rule "${rule.name}" deleted. Alerts it already raised are kept. The deletion is in the audit log.`);
      setConfirmId(null);
      setTick((t) => t + 1);
    } catch (e) {
      setMessage(`Could not delete the rule. ${e.message}`);
    } finally {
      setBusy(false);
      requestAnimationFrame(() => document.getElementById("rules-status")?.focus());
    }
  };

  const evaluate = async () => {
    setBusy(true); setMessage("");
    try {
      const r = await api(`/api/v1/models/${modelId}/evaluate`, { method: "POST" });
      setMessage(
        `Evaluated ${r.rules_evaluated} rule(s): ${r.alerts_created} new alert(s), ` +
        `${r.alerts_recovered} breach ending(s) recorded, ${r.alerts_existing} alert(s) already known.`
      );
    } catch (e) {
      setMessage(`Evaluation failed. ${e.message}`);
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <section aria-labelledby="rules-h" className="panel">
        <h2 id="rules-h">Policy rules</h2>
        <p>{rules.length === 0 ? "No rules are defined for this model." : `${rules.length} rule${rules.length === 1 ? "" : "s"} for this model.`}</p>
        <p className="note">
          A rule breaches in a window when the metric value meets its condition. An alert is raised
          only after the breach lasts the required number of consecutive windows. Rules are never
          deleted from the record: deleting hides a rule, and every change is written to the audit log.
        </p>
        <div className="toolbar">
          <button type="button" className="secondary" disabled={busy || !modelId || rules.length === 0} onClick={evaluate}>
            Evaluate rules now
          </button>
        </div>
        <p role="status" id="rules-status" tabIndex={-1} className="status">{message}</p>
        <ul className="alert-list">
          {rules.map((r) => (
            <li key={r.rule_id} id={`rule-card-${r.rule_id}`} className="alert-card">
              <div className="alert-head">
                <SeverityBadge severity={r.severity} />
                <span className={`badge ${r.enabled ? "ok" : "none"}`}>
                  <span aria-hidden="true">{r.enabled ? "✓" : "–"}</span> {r.enabled ? "Enabled" : "Disabled"}
                </span>
                <strong>{r.name}</strong>
              </div>
              <dl className="facts">
                <dt>Condition</dt>
                <dd>{r.metric.toUpperCase()} of {r.target} {CMP[r.comparator] || r.comparator} {r.threshold}, for {r.persistence} consecutive window{r.persistence === 1 ? "" : "s"}</dd>
                <dt>Rationale</dt>
                <dd>{r.rationale || "not recorded (rule created before rationales were required)"}</dd>
                <dt>Created</dt>
                <dd>{r.created_by}, {fmtTime(r.created_at)} (self-declared)</dd>
              </dl>
              <div className="actions">
                {confirmId === r.rule_id ? (
                  <>
                    <span>Delete this rule?</span>
                    <button type="button" className="secondary" autoFocus disabled={busy} onClick={() => remove(r)}>
                      Confirm delete<span className="sr">: {r.name}</span>
                    </button>
                    <button type="button" className="secondary" onClick={() => setConfirmId(null)}>Cancel</button>
                  </>
                ) : (
                  <>
                    <button type="button" className="secondary" disabled={busy} onClick={() => toggle(r)}>
                      {r.enabled ? "Disable" : "Enable"}<span className="sr"> rule: {r.name}</span>
                    </button>
                    <button type="button" className="secondary" disabled={busy} onClick={() => setConfirmId(r.rule_id)}>
                      Delete<span className="sr"> rule: {r.name}</span>
                    </button>
                  </>
                )}
              </div>
            </li>
          ))}
        </ul>
      </section>

      <section aria-labelledby="new-rule-h" className="panel">
        <h2 id="new-rule-h">New rule</h2>
        {metrics.length === 0 ? (
          <p>No metrics are stored for this model yet, so there is nothing to write a rule about. Compute them in the Metrics tab first.</p>
        ) : (
          <form onSubmit={submit} noValidate>
            <p className="note">
              The starting values change with the metric and the model type. They are not calibrated:
              set limits from this model's own history.
            </p>
            <div className="form-grid">
              <Field field="name" label="Rule name" error={errors.name} wide>
                <input id="rule-name" type="text" value={form.name} placeholder="Example: Age drift above 0.25"
                  onChange={(e) => setField("name", e.target.value)} {...aria("name")} />
              </Field>
              <Field field="metric" label="Metric" error={errors.metric}>
                <select id="rule-metric" value={form.metric} {...aria("metric")}
                  onChange={(e) => setForm((f) => ({ ...f, ...startingValues(e.target.value, targets, modelType) }))}>
                  {metrics.map((m) => <option key={m} value={m}>{m.toUpperCase()}</option>)}
                </select>
              </Field>
              <Field field="target" label="Target" error={errors.target}>
                <select id="rule-target" value={form.target} onChange={(e) => setField("target", e.target.value)} {...aria("target")}>
                  {targetsOfMetric.map((t) => <option key={t} value={t}>{t}</option>)}
                </select>
              </Field>
              <Field field="comparator" label="Breaches when the value is" error={errors.comparator}>
                <select id="rule-comparator" value={form.comparator} onChange={(e) => setField("comparator", e.target.value)} {...aria("comparator")}>
                  <option value="gt">greater than ( &gt; )</option>
                  <option value="gte">at least ( ≥ )</option>
                  <option value="lt">less than ( &lt; )</option>
                  <option value="lte">at most ( ≤ )</option>
                </select>
              </Field>
              <Field field="threshold" label="Threshold" error={errors.threshold}>
                <input id="rule-threshold" type="number" step="any" min="0" value={form.threshold}
                  onChange={(e) => setField("threshold", e.target.value)} {...aria("threshold")} />
              </Field>
              <Field field="persistence" label="Consecutive windows" error={errors.persistence}>
                <input id="rule-persistence" type="number" step="1" min="1" value={form.persistence}
                  onChange={(e) => setField("persistence", e.target.value)} {...aria("persistence")} />
              </Field>
              <Field field="severity" label="Severity" error={errors.severity}>
                <select id="rule-severity" value={form.severity} onChange={(e) => setField("severity", e.target.value)} {...aria("severity")}>
                  <option value="info">Info</option>
                  <option value="warning">Warning</option>
                  <option value="critical">Critical</option>
                </select>
              </Field>
              <Field field="rationale" label="Rationale" wide error={errors.rationale}
                hint={`Why this rule and this limit exist (at least 10 characters). Stored with the rule and written to the audit log. ${HINTS[form.metric] || ""}`}>
                <textarea id="rule-rationale" rows="3" value={form.rationale}
                  onChange={(e) => setField("rationale", e.target.value)} {...aria("rationale", true)} />
              </Field>
            </div>
            {errors._form && <p role="alert" className="error"><span aria-hidden="true">▲ </span>{errors._form}</p>}
            <div className="actions">
              <button type="submit" disabled={busy || !modelId}>{busy ? "Saving…" : "Create rule"}</button>
            </div>
          </form>
        )}
      </section>
    </>
  );
}