import { useState, useEffect } from "react";

/**
 * Minimal App shell for Phase 0.
 *
 * Does one useful thing: calls the backend health endpoint on mount
 * and displays the connection status. This proves the full stack works
 * end-to-end (React -> Vite proxy -> FastAPI -> Postgres + Redis).
 */
function App() {
  const [health, setHealth] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    fetch("/api/v1/health")
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return res.json();
      })
      .then((data) => setHealth(data))
      .catch((err) => setError(err.message));
  }, []);

  return (
    <div className="app">
      <header className="header">
        <h1>InterviewIQ</h1>
        <p className="tagline">
          AI-powered mock interviews that meet you where you are.
        </p>
      </header>

      <main className="main">
        <div className="status-card">
          <h2>System Status</h2>
          {error && (
            <div className="status-row error">
              <span>Backend</span>
              <span className="badge badge-error">Unreachable</span>
            </div>
          )}
          {health && (
            <>
              <div className="status-row">
                <span>Status</span>
                <span
                  className={`badge ${health.status === "healthy" ? "badge-ok" : "badge-warn"}`}
                >
                  {health.status}
                </span>
              </div>
              <div className="status-row">
                <span>Database</span>
                <span
                  className={`badge ${health.database === "connected" ? "badge-ok" : "badge-error"}`}
                >
                  {health.database}
                </span>
              </div>
              <div className="status-row">
                <span>Redis</span>
                <span
                  className={`badge ${health.redis === "connected" ? "badge-ok" : "badge-error"}`}
                >
                  {health.redis}
                </span>
              </div>
              <div className="status-row">
                <span>Version</span>
                <span className="badge">{health.version}</span>
              </div>
            </>
          )}
          {!health && !error && <p className="loading">Connecting...</p>}
        </div>

        <p className="phase-tag">Phase 0 — Setup Complete</p>
      </main>
    </div>
  );
}

export default App;
