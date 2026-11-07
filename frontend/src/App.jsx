import { useCallback, useEffect, useState } from "react";
import "./App.css";
import { api } from "./api.js";
import { Tabs } from "./components.jsx";
import MetricsView from "./MetricsView.jsx";
import AlertsView from "./AlertsView.jsx";
import RulesView from "./RulesView.jsx";

const TABS = [
  { id: "metrics", label: "Metrics" },
  { id: "alerts", label: "Alerts" },
  { id: "rules", label: "Rules" },
];

export default function App() {
  const [models, setModels] = useState([]);
  const [modelId, setModelId] = useState("");
  const [tab, setTab] = useState("metrics");
  const [loadError, setLoadError] = useState("");
  const [reviewer, setReviewer] = useState("");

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
    document.title = `Sentinel: ${TABS.find((t) => t.id === tab).label}`;
  }, [tab]);

  return (
    <>
      <a className="skip" href="#content">Skip to content</a>
      <main id="content" tabIndex={-1}>
        <header>
          <h1>Sentinel: model monitoring dashboard</h1>
          <p className="note">
            Prototype view of stored drift (PSI, KS) and fairness (demographic parity difference)
            metrics. Values come from stand-in models on public datasets; the guide levels are
            reading aids. A high value or an alert is a signal for human review, not a conclusion.
          </p>
        </header>

        <section aria-labelledby="model-h" className="panel">
          <h2 id="model-h">Model</h2>
          <label>Monitored model
            <select value={modelId} onChange={(e) => setModelId(e.target.value)}>
              {models.map((m) => (
                <option key={m.model_id} value={m.model_id}>
                  {m.model_id} ({m.decisions} decisions, {m.snapshots} snapshots)
                </option>
              ))}
            </select>
          </label>
          <label>Your name (written to the audit log when you change an alert; self-declared, not verified)
            <input id="reviewer" type="text" autoComplete="name" value={reviewer}
              onChange={(e) => setReviewer(e.target.value)} />
          </label>
          {loadError && <p role="alert" className="status">{loadError}</p>}
        </section>

        <Tabs tabs={TABS} active={tab} onChange={setTab} label="Dashboard sections" />
        <div role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`}>
          {tab === "metrics" && <MetricsView modelId={modelId} reloadModels={reloadModels} />}
          {tab === "alerts" && <AlertsView modelId={modelId} reviewer={reviewer} />}
          {tab === "rules" && (
            <RulesView modelId={modelId} model={models.find((m) => m.model_id === modelId)} reviewer={reviewer} />
          )}
        </div>
      </main>
    </>
  );
}