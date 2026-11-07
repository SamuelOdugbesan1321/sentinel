import { useRef } from "react";

// Tabs following the WAI-ARIA tabs pattern: arrow keys, Home and End move between
// tabs; only the selected tab is in the Tab order.
export function Tabs({ tabs, active, onChange, label }) {
  const refs = useRef({});
  const onKeyDown = (event) => {
    const i = tabs.findIndex((t) => t.id === active);
    let next = null;
    if (event.key === "ArrowRight") next = (i + 1) % tabs.length;
    else if (event.key === "ArrowLeft") next = (i - 1 + tabs.length) % tabs.length;
    else if (event.key === "Home") next = 0;
    else if (event.key === "End") next = tabs.length - 1;
    if (next === null) return;
    event.preventDefault();
    onChange(tabs[next].id);
    refs.current[tabs[next].id]?.focus();
  };
  return (
    <div role="tablist" aria-label={label} className="tabs" onKeyDown={onKeyDown}>
      {tabs.map((t) => (
        <button
          key={t.id}
          type="button"
          role="tab"
          id={`tab-${t.id}`}
          aria-selected={active === t.id}
          aria-controls={`panel-${t.id}`}
          tabIndex={active === t.id ? 0 : -1}
          ref={(el) => { refs.current[t.id] = el; }}
          className="tab"
          onClick={() => onChange(t.id)}
        >
          {t.label}
        </button>
      ))}
    </div>
  );
}

// Severity and status are always shown as a symbol plus a word, never by colour alone.
const SEVERITY = {
  critical: { label: "Critical", mark: "▲", cls: "bad" },
  warning: { label: "Warning", mark: "◆", cls: "warn" },
  info: { label: "Info", mark: "●", cls: "info" },
};
const ALERT_STATUS = {
  open: { label: "Open", mark: "○", cls: "bad" },
  acknowledged: { label: "Acknowledged", mark: "◐", cls: "warn" },
  resolved: { label: "Resolved", mark: "✓", cls: "ok" },
};

export function SeverityBadge({ severity }) {
  const s = SEVERITY[severity] || { label: severity, mark: "?", cls: "none" };
  return <span className={`badge ${s.cls}`}><span aria-hidden="true">{s.mark}</span> {s.label}</span>;
}

export function AlertStatusBadge({ status }) {
  const s = ALERT_STATUS[status] || { label: status, mark: "?", cls: "none" };
  return <span className={`badge ${s.cls}`}><span aria-hidden="true">{s.mark}</span> {s.label}</span>;
}