// Alerts view: a model's alerts with a status filter; reviewers can acknowledge or resolve them.

import { useEffect, useMemo, useState } from "react";
import { api, sendJson, fmtTime } from "./api.js";
import { AlertStatusBadge, SeverityBadge } from "./components.jsx";

// Symbols for the rule comparators.
const COMPARATOR = { gt: ">", gte: "≥", lt: "<", lte: "≤" };
// Status filter choices.
const FILTERS = [
  { id: "all", label: "All" },
  { id: "open", label: "Open" },
  { id: "acknowledged", label: "Acknowledged" },
  { id: "resolved", label: "Resolved" },
];

// Short text describing the breach that raised an alert.
function breachText(alert) {
  return alert.recovered_window_end
    ? `✓ Breach ended: the first window back within the limit ended ${fmtTime(alert.recovered_window_end)}.`
    : "▲ No recovery recorded yet: no window back within the limit has been checked since.";
}

// Alerts list for one model.
export default function AlertsView({ modelId, reviewer }) {
  const [alerts, setAlerts] = useState([]);
  const [filter, setFilter] = useState("all");
  const [loading, setLoading] = useState(false);
  const [message, setMessage] = useState("");
  const [busyId, setBusyId] = useState(null);
  const [tick, setTick] = useState(0);

  useEffect(() => {
    if (!modelId) { setAlerts([]); return undefined; }
    let cancelled = false;
    setLoading(true);
    api(`/api/v1/models/${modelId}/alerts`)
      .then((rows) => { if (!cancelled) setAlerts(rows); })
      .catch((e) => { if (!cancelled) setMessage(`Could not load alerts. ${e.message}`); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [modelId, tick]);

  const counts = useMemo(() => {
    const c = { all: alerts.length, open: 0, acknowledged: 0, resolved: 0 };
    alerts.forEach((a) => { c[a.status] += 1; });
    return c;
  }, [alerts]);

  const shown = alerts.filter((a) => filter === "all" || a.status === filter);

  const act = async (alert, status) => {
    if (!reviewer.trim()) {
      setMessage("Enter your name in the Model section before changing an alert.");
      document.getElementById("reviewer")?.focus();
      return;
    }
    setBusyId(alert.alert_id);
    setMessage("");
    try {
      await sendJson(`/api/v1/alerts/${alert.alert_id}`, "PATCH", { status, by: reviewer.trim() });
      setMessage(`Alert "${alert.rule_name}" (window ending ${fmtTime(alert.window_end)}) marked ${status}. The change is recorded in the audit log.`);
      setTick((t) => t + 1);
    } catch (e) {
      setMessage(`Could not change the alert. ${e.message}`);
    } finally {
      setBusyId(null);
    }
    requestAnimationFrame(() => {
      (document.getElementById(`alert-${alert.alert_id}`) || document.getElementById("alerts-status"))?.focus();
    });
  };

  const summary = alerts.length === 0
    ? "No alerts have been raised for this model."
    : `${alerts.length} alert${alerts.length === 1 ? "" : "s"}: ${counts.open} open, ` +
      `${counts.acknowledged} acknowledged, ${counts.resolved} resolved.`;

  return (
    <section aria-labelledby="alerts-h" className="panel" aria-busy={loading}>
      <h2 id="alerts-h">Alerts</h2>
      <p>{summary}</p>
      <p className="note">
        An alert means a policy rule was breached for the required number of consecutive windows.
        It is a signal for human review. The status can be changed here; the change and who
        made it (self-declared) are written to the audit log.
      </p>
      <div className="toolbar">
        <label className="inline">Show
          <select value={filter} onChange={(e) => setFilter(e.target.value)}>
            {FILTERS.map((f) => (
              <option key={f.id} value={f.id}>{f.label} ({counts[f.id]})</option>
            ))}
          </select>
        </label>
        <button type="button" className="secondary" onClick={() => setTick((t) => t + 1)}>Refresh</button>
      </div>
      <p role="status" id="alerts-status" tabIndex={-1} className="status">{message}</p>

      {alerts.length > 0 && shown.length === 0 && <p>No alerts with this status.</p>}
      <ul className="alert-list">
        {shown.map((a) => (
          <li key={a.alert_id} id={`alert-${a.alert_id}`} tabIndex={-1} className="alert-card">
            <div className="alert-head">
              <SeverityBadge severity={a.severity} />
              <AlertStatusBadge status={a.status} />
              <strong>{a.rule_name}</strong>
            </div>
            <p>{a.message}</p>
            <dl className="facts">
              <dt>Condition</dt>
              <dd>{a.metric.toUpperCase()} of {a.target} {COMPARATOR[a.comparator] || a.comparator} {a.threshold}</dd>
              <dt>Raised</dt>
              <dd>{fmtTime(a.raised_at)}, for the window ending {fmtTime(a.window_end)}</dd>
              <dt>Breach</dt>
              <dd>{breachText(a)}</dd>
              <dt>Rule rationale</dt>
              <dd>{a.rationale || "not recorded (rule created before rationales were required)"}</dd>
            </dl>
            <div className="actions">
              {a.status === "open" && (
                <button type="button" className="secondary" disabled={busyId === a.alert_id}
                  onClick={() => act(a, "acknowledged")}>
                  Acknowledge<span className="sr"> alert: {a.rule_name}, window ending {fmtTime(a.window_end)}</span>
                </button>
              )}
              {a.status !== "resolved" && (
                <button type="button" className="secondary" disabled={busyId === a.alert_id}
                  onClick={() => act(a, "resolved")}>
                  Resolve<span className="sr"> alert: {a.rule_name}, window ending {fmtTime(a.window_end)}</span>
                </button>
              )}
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}