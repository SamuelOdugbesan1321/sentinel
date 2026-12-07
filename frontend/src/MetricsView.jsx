// Metrics view: PSI, KS and DPD values of a model over time.

import { useEffect, useMemo, useState } from "react";
import { api, fmt, fmtTime } from "./api.js";
import { Pager, usePaged } from "./components.jsx";

// Conventional PSI guide levels (stable / moderate / significant). They are shown as
// reading aids only: nothing here raises an alert, and each model's real thresholds
// should be calibrated on its own data.
const PSI_MODERATE = 0.1;
const PSI_SIGNIFICANT = 0.25;

// Reading aid for a PSI value (stable, moderate or significant) using the two limits above.
function psiStatus(value) {
  if (value >= PSI_SIGNIFICANT) return { label: "Significant shift", mark: "▲", cls: "bad" };
  if (value >= PSI_MODERATE) return { label: "Moderate shift", mark: "◆", cls: "warn" };
  return { label: "Stable", mark: "●", cls: "ok" };
}

// Shows a metric value together with a text status, never colour alone.
function Status({ metric, value }) {
  if (metric === "psi") {
    const s = psiStatus(value);
    return <span className={`badge ${s.cls}`}><span aria-hidden="true">{s.mark}</span> {s.label}</span>;
  }
  return <span className="badge none">No guide level</span>;
}

// Small line chart of metric values over time, drawn without a chart library.
function LineChart({ series }) {
  const W = 760, H = 300, L = 56, R = 20, T = 16, B = 44;
  const pts = series.points;
  if (pts.length === 0) return <p>No snapshots for this series.</p>;
  const isPsi = series.metric === "psi";
  const maxValue = Math.max(...pts.map((p) => p.value), isPsi ? PSI_SIGNIFICANT : 0.1);
  const top = maxValue * 1.1;
  const x = (i) => L + (pts.length === 1 ? (W - L - R) / 2 : (i * (W - L - R)) / (pts.length - 1));
  const y = (v) => T + (1 - v / top) * (H - T - B);
  const path = pts.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p.value).toFixed(1)}`).join(" ");
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((f) => f * top);
  const last = pts[pts.length - 1];
  const description =
    `${series.metric.toUpperCase()} of ${series.target}: ${pts.length} snapshots from ` +
    `${fmtTime(pts[0].window_end)} to ${fmtTime(last.window_end)}; ` +
    `lowest ${fmt(Math.min(...pts.map((p) => p.value)))}, ` +
    `highest ${fmt(Math.max(...pts.map((p) => p.value)))}, latest ${fmt(last.value)}.`;
  return (
    <figure className="chart">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={description}>
        {ticks.map((t) => (
          <g key={t}>
            <line x1={L} x2={W - R} y1={y(t)} y2={y(t)} className="grid" />
            <text x={L - 8} y={y(t) + 4} textAnchor="end" className="tick">{t.toFixed(2)}</text>
          </g>
        ))}
        {isPsi && [PSI_MODERATE, PSI_SIGNIFICANT].map((level) =>
          level < top ? (
            <g key={level}>
              <line x1={L} x2={W - R} y1={y(level)} y2={y(level)} className="ref" />
              <text x={W - R - 4} y={y(level) - 4} textAnchor="end" className="reftext">
                {level === PSI_MODERATE ? "0.10 moderate" : "0.25 significant"}
              </text>
            </g>
          ) : null
        )}
        <path d={path} className="line" />
        {pts.map((p, i) => (
          <circle key={p.window_end} cx={x(i)} cy={y(p.value)} r="3.5" className="dot">
            <title>{`${fmtTime(p.window_end)}: ${fmt(p.value)} (window of ${p.window_size})`}</title>
          </circle>
        ))}
        <text x={L} y={H - 12} className="tick">{fmtTime(pts[0].window_end)}</text>
        <text x={W - R} y={H - 12} textAnchor="end" className="tick">{fmtTime(last.window_end)}</text>
        <text x={(L + W - R) / 2} y={H - 12} textAnchor="middle" className="tick">window end time</text>
      </svg>
      <figcaption>
        {series.metric.toUpperCase()} for <strong>{series.target}</strong>, one point per rolling
        window of {last.window_size} decisions. {isPsi && "Dashed lines mark the conventional 0.10 and 0.25 PSI levels."}
      </figcaption>
    </figure>
  );
}

// Metrics for one model.
export default function MetricsView({ modelId, reloadModels }) {
  const [targets, setTargets] = useState([]);
  const [selected, setSelected] = useState(null);
  const [series, setSeries] = useState(null);
  const [filter, setFilter] = useState("all");
  const [params, setParams] = useState({ baseline: 2000, window: 500, step: 100 });
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  const loadTargets = (id, keep) =>
    api(`/api/v1/models/${id}/metrics/targets`).then((rows) => {
      setTargets(rows);
      if (keep && rows.some((r) => r.metric === keep.metric && r.target === keep.target)) return;
      const psi = rows.filter((r) => r.metric === "psi").sort((a, b) => b.latest - a.latest);
      setSelected(psi[0] || rows[0] || null);
    });

  useEffect(() => {
    if (!modelId) return;
    setSelected(null); setSeries(null); setMessage("");
    loadTargets(modelId).catch((e) => setMessage(`Could not load metrics. ${e.message}`));
  }, [modelId]);

  useEffect(() => {
    if (!modelId || !selected) { setSeries(null); return; }
    api(`/api/v1/models/${modelId}/metrics?metric=${selected.metric}&target=${encodeURIComponent(selected.target)}`)
      .then(setSeries)
      .catch((e) => setMessage(`Could not load the series. ${e.message}`));
  }, [modelId, selected]);

  const recompute = async (event) => {
    event.preventDefault();
    setBusy(true); setMessage("");
    const q = new URLSearchParams(params).toString();
    try {
      const out = await api(`/api/v1/models/${modelId}/metrics/run?${q}`, { method: "POST" });
      setMessage(`Recomputed: ${out.snapshots_written} snapshot rows written.`);
      await loadTargets(modelId, selected);
      await reloadModels();
    } catch (e) {
      setMessage(`Recompute failed. ${e.message}`);
    } finally {
      setBusy(false);
    }
  };

  const shown = useMemo(
    () => targets.filter((t) => filter === "all" || t.metric === filter),
    [targets, filter]
  );
  const summaryPaged = usePaged(shown, 15, `${modelId}|${filter}`);
  const trendPaged = usePaged(series ? series.points : [], 10,
    `${modelId}|${selected ? selected.metric + selected.target : ""}`);
  const attention = targets.filter((t) => t.metric === "psi" && t.latest >= PSI_SIGNIFICANT).length;

  return (
    <>
      <section aria-labelledby="controls-h" className="panel">
        <h2 id="controls-h">Computation</h2>
        <form onSubmit={recompute} className="controls">
          {["baseline", "window", "step"].map((name) => (
            <label key={name}>{name[0].toUpperCase() + name.slice(1)}
              <input type="number" min="1" value={params[name]}
                onChange={(e) => setParams({ ...params, [name]: e.target.value })} />
            </label>
          ))}
          <button type="submit" disabled={busy || !modelId}>{busy ? "Computing…" : "Recompute metrics"}</button>
        </form>
        <p role="status" className="status">{message}</p>
      </section>

      <div className="metrics-grid">
      <section aria-labelledby="summary-h" className="panel">
        <h2 id="summary-h">Latest values</h2>
        <p>
          {targets.length === 0
            ? "No metrics stored for this model yet. Use “Recompute metrics”."
            : `${attention} of ${targets.filter((t) => t.metric === "psi").length} monitored features are at or above the 0.25 PSI level in their latest window.`}
        </p>
        <label className="inline">Show
          <select value={filter} onChange={(e) => setFilter(e.target.value)}>
            <option value="all">all metrics</option>
            <option value="psi">PSI (feature drift)</option>
            <option value="ks">KS (score drift)</option>
            <option value="dpd">DPD (fairness)</option>
          </select>
        </label>
        <div className="scroll">
          <table>
            <caption className="sr">Latest metric values for the selected model. Select a row to plot it.</caption>
            <thead>
              <tr><th>Metric</th><th>Target</th><th>Latest</th><th>Highest</th><th>Snapshots</th><th>Reading</th><th>Plot</th></tr>
            </thead>
            <tbody>
              {summaryPaged.rows.map((t) => {
                const isSel = selected && selected.metric === t.metric && selected.target === t.target;
                return (
                  <tr key={t.metric + t.target} className={isSel ? "sel" : ""}>
                    <td>{t.metric.toUpperCase()}</td>
                    <td>{t.target}</td>
                    <td className="num">{fmt(t.latest)}</td>
                    <td className="num">{fmt(t.highest)}</td>
                    <td className="num">{t.snapshots}</td>
                    <td><Status metric={t.metric} value={t.latest} /></td>
                    <td>
                      <button type="button" className="link" aria-pressed={isSel}
                        onClick={() => setSelected(t)}>{isSel ? "Showing" : "Show trend"}</button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <Pager paged={summaryPaged} label="Latest values" />
      </section>

      <section aria-labelledby="trend-h" className="panel">
        <h2 id="trend-h">Trend</h2>
        {series ? (
          <>
            <LineChart series={series} />
            <details>
              <summary>Show the values as a table</summary>
              <div className="scroll">
                <table>
                  <thead><tr><th>Window end</th><th>Window size</th><th>Value</th>{series.metric === "ks" && <th>p-value</th>}</tr></thead>
                  <tbody>
                    {trendPaged.rows.map((p) => (
                      <tr key={p.window_end}>
                        <td>{fmtTime(p.window_end)}</td><td className="num">{p.window_size}</td>
                        <td className="num">{fmt(p.value, 4)}</td>
                        {series.metric === "ks" && <td className="num">{p.p_value < 0.0001 ? "<0.0001" : fmt(p.p_value, 4)}</td>}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <Pager paged={trendPaged} label="Trend values" />
            </details>
          </>
        ) : (
          <p>Select a metric above to see its trend.</p>
        )}
      </section>

      </div>

      <p className="note">
        Metrics are computed on count-based rolling windows. Small windows inflate PSI, so
        compare values only between series computed with the same window size.
      </p>
    </>
  );
}