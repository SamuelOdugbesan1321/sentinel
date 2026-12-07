// Audit view: the audit log with a type filter and the hash-chain check.

import { useEffect, useState } from "react";
import { api, fmtTime } from "./api.js";
import { Pager, usePaged } from "./components.jsx";

// Audit entry types offered as filters.
const TYPES = [
  { id: "all", label: "All types" },
  { id: "decision", label: "Decisions" },
  { id: "metric", label: "Metric runs" },
  { id: "alert", label: "Alerts" },
  { id: "rule_change", label: "Rule changes" },
];
// Display names of the entry types.
const TYPE_LABEL = {
  decision: "Decision batch",
  metric: "Metric run",
  alert: "Alert",
  rule_change: "Rule change",
};

// Name shown in the 'who' column for an entry.
function who(entry) {
  const p = entry.payload || {};
  return p.by || (p.rule && p.rule.created_by) || p.created_by || "-";
}

// Short description shown in the 'what' column for an entry.
function what(entry) {
  const p = entry.payload || {};
  if (entry.entry_type === "alert") {
    if (p.event === "status_changed") return `Alert ${p.from} to ${p.to}`;
    return `Alert ${p.event || "event"}`;
  }
  if (entry.entry_type === "rule_change") {
    const name = p.rule && p.rule.name ? `: ${p.rule.name}` : "";
    return `Rule ${p.action || "changed"}${name}`;
  }
  return TYPE_LABEL[entry.entry_type] || entry.entry_type;
}

// Audit log for one model.
export default function AuditView({ modelId }) {
  const [entries, setEntries] = useState([]);
  const [filter, setFilter] = useState("all");
  const [loading, setLoading] = useState(false);
  const [message, setMessage] = useState("");
  const [check, setCheck] = useState(null);
  const [checking, setChecking] = useState(false);
  const [tick, setTick] = useState(0);

  useEffect(() => {
    if (!modelId) { setEntries([]); return undefined; }
    let cancelled = false;
    setLoading(true);
    setMessage("");
    const type = filter === "all" ? "" : `&entry_type=${filter}`;
    api(`/api/v1/models/${modelId}/audit?limit=300${type}`)
      .then((rows) => { if (!cancelled) setEntries(rows); })
      .catch((e) => { if (!cancelled) setMessage(`Could not load the audit log. ${e.message}`); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [modelId, filter, tick]);

  const verify = async () => {
    setChecking(true);
    setMessage("");
    try {
      setCheck(await api("/api/v1/audit/verify"));
    } catch (e) {
      setCheck(null);
      setMessage(`Could not verify the chain. ${e.message}`);
    } finally {
      setChecking(false);
    }
    requestAnimationFrame(() => document.getElementById("audit-status")?.focus());
  };

  const paged = usePaged(entries, 15, `${modelId}|${filter}|${tick}`);

  return (
    <section aria-labelledby="audit-h" className="panel" aria-busy={loading}>
      <h2 id="audit-h">Audit log</h2>
      <p className="note">
        Every decision batch, metric run, alert change and rule change is written to the audit log
        as a chain of hashes: each entry holds the hash of the entry before it. Verification
        recomputes the whole chain (all models) and reports the first entry that no longer matches.
        The chain is stored in the database it protects.
      </p>
      <div className="toolbar">
        <button type="button" onClick={verify} disabled={checking}>Verify chain</button>
        <label className="inline">Show
          <select value={filter} onChange={(e) => setFilter(e.target.value)}>
            {TYPES.map((t) => <option key={t.id} value={t.id}>{t.label}</option>)}
          </select>
        </label>
        <button type="button" className="secondary" onClick={() => setTick((t) => t + 1)}>Refresh</button>
      </div>
      <p role="status" id="audit-status" tabIndex={-1} className="status">
        {check && check.ok && (
          <span><span className="badge ok">Intact</span> {check.entries} entries checked, no bad entry.</span>
        )}
        {check && !check.ok && (
          <span><span className="badge bad">Broken</span> The first entry that does not match is number {check.first_bad_entry_id}.</span>
        )}
        {!check && message}
      </p>
      {check && message && <p className="error">{message}</p>}

      {entries.length === 0 && !loading && <p>No audit entries for this model and filter.</p>}
      {entries.length > 0 && (
        <>
          <p>Showing the newest {entries.length} entries of this model, newest first.</p>
          <table className="audit-table">
            <caption className="sr">Audit entries, newest first</caption>
            <thead>
              <tr>
                <th scope="col">No.</th>
                <th scope="col">Time</th>
                <th scope="col">Type</th>
                <th scope="col">What</th>
                <th scope="col">Who</th>
                <th scope="col">Hash</th>
                <th scope="col">Details</th>
              </tr>
            </thead>
            <tbody>
              {paged.rows.map((e) => (
                <tr key={e.entry_id}>
                  <td>{e.entry_id}</td>
                  <td>{fmtTime(e.logged_at)}</td>
                  <td>{TYPE_LABEL[e.entry_type] || e.entry_type}</td>
                  <td>{what(e)}</td>
                  <td>{who(e)}</td>
                  <td className="audit-hash">{e.entry_hash.slice(0, 12)}</td>
                  <td>
                    <details>
                      <summary>Show<span className="sr"> details of entry {e.entry_id}</span></summary>
                      <pre className="audit-json">{
`previous hash: ${e.prev_hash}
entry hash:    ${e.entry_hash}
${JSON.stringify(e.payload, null, 2)}`}</pre>
                    </details>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <Pager paged={paged} label="Audit entries" />
        </>
      )}
    </section>
  );
}