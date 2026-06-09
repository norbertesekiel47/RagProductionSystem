"use client";

import { useEffect, useState } from "react";
import { getMetrics, getRecentQueries, type Metrics, type QueryLogRow } from "../lib/api";

type Window = "24h" | "7d";

function fmt(value: number | null, suffix = ""): string {
  if (value === null || value === undefined) return "n/a";
  return `${value}${suffix}`;
}

function truncate(text: string, max = 80): string {
  return text.length > max ? `${text.slice(0, max)}…` : text;
}

export default function MetricsPage() {
  const [windowParam, setWindowParam] = useState<Window>("24h");
  const [metrics, setMetrics] = useState<Metrics | null>(null);
  const [queries, setQueries] = useState<QueryLogRow[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    Promise.all([getMetrics(windowParam), getRecentQueries(25)])
      .then(([m, q]) => {
        if (active) {
          setMetrics(m);
          setQueries(q);
          setError(null);
        }
      })
      .catch((err: Error) => {
        if (active) setError(err.message || "Failed to load metrics");
      });
    return () => {
      active = false;
    };
  }, [windowParam]);

  const tiles: { id: string; label: string; value: string }[] = [
    { id: "query_count", label: "Total queries", value: metrics ? String(metrics.query_count) : "—" },
    {
      id: "refusal_rate",
      label: "Refusal rate",
      value: metrics ? `${(metrics.refusal_rate * 100).toFixed(1)}%` : "—",
    },
    {
      id: "avg_latency",
      label: "Avg latency",
      value: metrics ? fmt(metrics.avg_latency_ms, " ms") : "—",
    },
    {
      id: "total_cost",
      label: "Total cost",
      value: metrics ? `$${metrics.total_cost_usd.toFixed(4)}` : "—",
    },
    {
      id: "avg_faithfulness",
      label: "Avg faithfulness",
      value: metrics ? fmt(metrics.avg_faithfulness) : "—",
    },
  ];

  return (
    <main className="metrics">
      <h1>Metrics</h1>

      <div className="window-toggle" role="group" aria-label="Time window">
        {(["24h", "7d"] as Window[]).map((w) => (
          <button
            key={w}
            type="button"
            aria-pressed={windowParam === w}
            className={windowParam === w ? "active" : ""}
            onClick={() => setWindowParam(w)}
          >
            {w}
          </button>
        ))}
      </div>

      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}

      <div className="tiles">
        {tiles.map((tile) => (
          <div key={tile.id} className="tile" data-testid={`tile-${tile.id}`}>
            <span className="tile-label">{tile.label}</span>
            <span className="tile-value">{tile.value}</span>
          </div>
        ))}
      </div>

      <section aria-labelledby="recent-heading">
        <h2 id="recent-heading">Recent queries</h2>
        <div data-testid="recent-queries">
          {queries.length === 0 ? (
            <p className="empty-state">No queries yet</p>
          ) : (
            <table>
              <thead>
                <tr>
                  <th>Query</th>
                  <th>Status</th>
                  <th>Latency</th>
                  <th>Cost</th>
                </tr>
              </thead>
              <tbody>
                {queries.map((q) => (
                  <tr key={q.id}>
                    <td>{truncate(q.query_text)}</td>
                    <td>{q.status}</td>
                    <td>{q.latency_ms !== null ? `${q.latency_ms} ms` : "—"}</td>
                    <td>{q.cost_usd !== null ? `$${q.cost_usd.toFixed(4)}` : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </section>
    </main>
  );
}
