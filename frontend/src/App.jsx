import { useEffect, useState } from "react";

export default function App() {
  const [status, setStatus] = useState("checking...");

  useEffect(() => {
    fetch("/health")
      .then((r) => r.json())
      .then((d) => setStatus(d.status))
      .catch(() => setStatus("unreachable"));
  }, []);

  return (
    <main style={{ fontFamily: "sans-serif", padding: "2rem" }}>
      <h1>Sentinel</h1>
      <p>AI governance and monitoring dashboard (skeleton).</p>
      <p>Backend status: <strong>{status}</strong></p>
    </main>
  );
}
