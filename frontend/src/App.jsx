// Root component: header, side navigation and the active view (Metrics, Alerts, Rules or Audit).

import { useCallback, useEffect, useState } from "react";
import "./App.css";
import { api } from "./api.js";
import { Tabs } from "./components.jsx";
import MetricsView from "./MetricsView.jsx";
import AlertsView from "./AlertsView.jsx";
import RulesView from "./RulesView.jsx";
import AuditView from "./AuditView.jsx";

// Display names of the four views.
const LABELS = { metrics: "Metrics", alerts: "Alerts", rules: "Rules", audit: "Audit" };
// Browser storage key for the side navigation's open/closed state.
const NAV_KEY = "sentinel.navOpen";

// Shares the selected model and the reviewer name with the views.
export default function App() {
  const [models, setModels] = useState([]);
  const [modelId, setModelId] = useState("");
  const [tab, setTab] = useState("metrics");
  const [loadError, setLoadError] = useState("");
  const [reviewer, setReviewer] = useState("");
  const [openAlerts, setOpenAlerts] = useState(null);
  const [navOpen, setNavOpen] = useState(() => {
    try { return localStorage.getItem(NAV_KEY) !== "0"; } catch { return true; }
  });

  useEffect(() => {
    try { localStorage.setItem(NAV_KEY, navOpen ? "1" : "0"); } catch { /* storage unavailable */ }
  }, [navOpen]);

  const reloadModels = useCallback(async () => {
    const rows = await api("/api/v1/models");
    setModels(rows);
    return rows;
  }, []);

  useEffect(() => {
    reloadModels()
      .then((rows) => {
        const first = rows.find((r) => r.snapshots > 0) || rows[0];
        if (first) setModelId(first.model_id);
      })
      .catch((e) => setLoadError(`Could not load models. ${e.message}`));
  }, [reloadModels]);

  useEffect(() => {
    document.title = `Sentinel: ${LABELS[tab]}`;
  }, [tab]);

  // The number of open alerts is shown next to "Alerts" as text; it is refreshed
  // when the model or the section changes.
  useEffect(() => {
    if (!modelId) { setOpenAlerts(null); return undefined; }
    let cancelled = false;
    api(`/api/v1/models/${modelId}/alerts?status=open`)
      .then((rows) => { if (!cancelled) setOpenAlerts(rows.length); })
      .catch(() => { if (!cancelled) setOpenAlerts(null); });
    return () => { cancelled = true; };
  }, [modelId, tab]);

  const tabs = [
    { id: "metrics", label: LABELS.metrics },
    { id: "alerts", label: LABELS.alerts, extra: openAlerts ? `${openAlerts} open` : "" },
    { id: "rules", label: LABELS.rules },
    { id: "audit", label: LABELS.audit },
  ];

  return (
    <>
      <a className="skip" href="#content">Skip to content</a>
      <div className={navOpen ? "app" : "app nav-collapsed"}>
        <header className="topbar">
          <button type="button" className="nav-toggle" id="nav-toggle"
            aria-expanded={navOpen} aria-controls="sidenav"
            aria-label={navOpen ? "Hide navigation" : "Show navigation"}
            title={navOpen ? "Hide navigation" : "Show navigation"}
            onClick={() => setNavOpen((open) => !open)}>
            <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true" focusable="false"
              fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
              <rect x="3" y="4" width="18" height="16" rx="2" />
              <path d="M9 4v16" />
            </svg>
          </button>
          <h1 className="brand">Sentinel<span>model monitoring</span></h1>
          <div className="topbar-fields">
            <label className="hdr-field"><span>Model</span>
              <select value={modelId} onChange={(e) => setModelId(e.target.value)}>
                {models.map((m) => (
                  <option key={m.model_id} value={m.model_id}>
                    {m.model_id} ({m.decisions} decisions, {m.snapshots} snapshots)
                  </option>
                ))}
              </select>
            </label>
            <label className="hdr-field"><span>Your name (unverified)</span>
              <input id="reviewer" type="text" autoComplete="name" value={reviewer}
                aria-describedby="reviewer-help" onChange={(e) => setReviewer(e.target.value)} />
            </label>
            <span id="reviewer-help" className="sr">
              Self-declared. Written to the audit log when you change an alert or a rule. It is not verified.
            </span>
          </div>
        </header>

        <nav className="sidenav" id="sidenav" aria-label="Dashboard sections">
          <Tabs tabs={tabs} active={tab} onChange={setTab} label="Dashboard sections" orientation="vertical" />
        </nav>

        <main id="content" tabIndex={-1}>
          {loadError && <p role="alert" className="error"><span aria-hidden="true">▲ </span>{loadError}</p>}
          <p className="note">
            Prototype view of stored drift (PSI, KS) and fairness (demographic parity difference)
            metrics. Values come from stand-in models on public datasets; the guide levels are
            reading aids. A high value or an alert is a signal for human review, not a conclusion.
          </p>
          <div role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`}>
            {tab === "metrics" && <MetricsView modelId={modelId} reloadModels={reloadModels} />}
            {tab === "alerts" && <AlertsView modelId={modelId} reviewer={reviewer} />}
            {tab === "audit" && <AuditView modelId={modelId} />}
            {tab === "rules" && (
              <RulesView modelId={modelId} model={models.find((m) => m.model_id === modelId)} reviewer={reviewer} />
            )}
          </div>
        </main>
      </div>
    </>
  );
}