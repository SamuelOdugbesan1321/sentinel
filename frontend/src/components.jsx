// Shared components: tabs, severity and status badges, and paging.

import { useEffect, useRef, useState } from "react";

// Tabs following the WAI-ARIA tabs pattern. Horizontal: Left/Right arrows. Vertical
// (the side navigation): Up/Down arrows. Home and End work in both. Only the selected
// tab is in the Tab order. A tab may carry a short text note (`extra`, e.g. "4 open").
export function Tabs({ tabs, active, onChange, label, orientation = "horizontal" }) {
  const refs = useRef({});
  const vertical = orientation === "vertical";
  const prevKey = vertical ? "ArrowUp" : "ArrowLeft";
  const nextKey = vertical ? "ArrowDown" : "ArrowRight";
  const onKeyDown = (event) => {
    const i = tabs.findIndex((t) => t.id === active);
    let next = null;
    if (event.key === nextKey) next = (i + 1) % tabs.length;
    else if (event.key === prevKey) next = (i - 1 + tabs.length) % tabs.length;
    else if (event.key === "Home") next = 0;
    else if (event.key === "End") next = tabs.length - 1;
    if (next === null) return;
    event.preventDefault();
    onChange(tabs[next].id);
    refs.current[tabs[next].id]?.focus();
  };
  return (
    <div role="tablist" aria-label={label} aria-orientation={orientation}
      className={vertical ? "tabs vertical" : "tabs"} onKeyDown={onKeyDown}>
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
          <span>{t.label}</span>
          {t.extra ? <span className="tab-extra"> {t.extra}</span> : null}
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

// Severity as a symbol plus a word.
export function SeverityBadge({ severity }) {
  const s = SEVERITY[severity] || { label: severity, mark: "?", cls: "none" };
  return <span className={`badge ${s.cls}`}><span aria-hidden="true">{s.mark}</span> {s.label}</span>;
}

// Alert status as a symbol plus a word.
export function AlertStatusBadge({ status }) {
  const s = ALERT_STATUS[status] || { label: status, mark: "?", cls: "none" };
  return <span className={`badge ${s.cls}`}><span aria-hidden="true">{s.mark}</span> {s.label}</span>;
}
// Paging for long lists. Pages reset to 1 when `resetKey` or the page size changes.
export function usePaged(items, initialSize, resetKey) {
  const [size, setSize] = useState(initialSize);
  const [page, setPage] = useState(1);
  useEffect(() => { setPage(1); }, [resetKey, size]);
  const pages = Math.max(1, Math.ceil(items.length / size));
  const current = Math.min(page, pages);
  const start = (current - 1) * size;
  return { rows: items.slice(start, start + size), page: current, pages, size, setPage, setSize, total: items.length, start };
}

// Previous/Next stay focusable at the ends (aria-disabled, not disabled) so keyboard
// focus is never dropped; the status text is announced when the page changes.
export function Pager({ paged, label }) {
  const { page, pages, size, setPage, setSize, total, start, rows } = paged;
  if (total <= 10) return null;
  const first = total === 0 ? 0 : start + 1;
  const last = start + rows.length;
  return (
    <nav className="pager" aria-label={`${label} pages`}>
      <span className="pager-info" role="status">
        Showing {first}-{last} of {total} (page {page} of {pages})
      </span>
      <label className="inline">Rows per page
        <select value={size} onChange={(e) => setSize(Number(e.target.value))}>
          {[10, 15, 25, 50].map((n) => <option key={n} value={n}>{n}</option>)}
        </select>
      </label>
      <button type="button" aria-disabled={page <= 1}
        onClick={() => { if (page > 1) setPage(page - 1); }}>Previous</button>
      <button type="button" aria-disabled={page >= pages}
        onClick={() => { if (page < pages) setPage(page + 1); }}>Next</button>
    </nav>
  );
}