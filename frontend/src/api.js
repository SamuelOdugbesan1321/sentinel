// Small helpers shared by the dashboard views.

// Turn the error detail of an API response into a message and per-field messages.
function parseDetail(detail) {
  if (typeof detail === "string") return { text: detail, fields: {} };
  if (Array.isArray(detail)) {
    const fields = {};
    const parts = detail.map((d) => {
      const loc = Array.isArray(d.loc) ? d.loc.filter((x) => x !== "body") : [];
      const name = loc.length ? String(loc[loc.length - 1]) : "";
      if (name && !fields[name]) fields[name] = d.msg;
      return name ? `${name}: ${d.msg}` : d.msg;
    });
    return { text: parts.join("; "), fields };
  }
  return { text: JSON.stringify(detail), fields: {} };
}

// Call the backend and return the parsed JSON; throw an Error with status and field messages on failure.
export async function api(path, options) {
  const res = await fetch(path, options);
  if (!res.ok) {
    let parsed = { text: res.statusText, fields: {} };
    try {
      const body = await res.json();
      parsed = parseDetail(body.detail);
    } catch (_) { /* keep the status text */ }
    const err = new Error(`${res.status}: ${parsed.text}`);
    err.status = res.status;
    err.fields = parsed.fields;
    throw err;
  }
  return res.json();
}

// Send a JSON body with the given HTTP method.
export function sendJson(path, method, body) {
  return api(path, {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

// Number with fixed decimals, or a dash if there is no value.
export function fmt(value, digits = 3) {
  return value === null || value === undefined ? "–" : Number(value).toFixed(digits);
}

// UTC time as 'YYYY-MM-DD HH:MM UTC'.
export function fmtTime(iso) {
  return new Date(iso).toISOString().replace("T", " ").slice(0, 16) + " UTC";
}