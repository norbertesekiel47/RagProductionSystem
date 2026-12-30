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

function statusPill(status: string): string {
  const s = status.toLowerCase();
  if (s === "answered") return "pill pill-pass";
  if (s === "refused") return "pill pill-warn";
  if (s === "error" || s === "failed") return "pill pill-fail";
  if (s === "clarify") return "pill pill-info";
  return "pill";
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

  const tiles: { id: string; label: string; value: string; foot?: string }[] = [
    {
      id: "query_count",
      label: "Total queries",
      value: metrics ? String(metrics.query_count) : "—",
      foot: `window ${windowParam}`,
    },
    {
      id: "refusal_rate",
      label: "Refusal rate",
      value: metrics ? `${(metrics.refusal_rate * 100).toFixed(1)}%` : "—",
      foot: "answered from sources only",
    },
    {
      id: "avg_latency",
      label: "Avg latency",
      value: metrics ? fmt(metrics.avg_latency_ms, " ms") : "—",
      foot: metrics && metrics.latency_p95_ms !== null ? `p95 ${metrics.latency_p95_ms} ms` : undefined,
    },
    {
      id: "total_cost",
      label: "Total cost",
      value: metrics ? `$${metrics.total_cost_usd.toFixed(4)}` : "—",
      foot: "USD, all models",
    },
    {
      id: "avg_faithfulness",
      label: "Avg faithfulness",
      value: metrics ? fmt(metrics.avg_faithfulness) : "—",
      foot: "0–1, judge score",
    },
  ];

  const latencyRows = metrics
    ? ([
        { key: "p50", label: "p50", value: metrics.latency_p50_ms },
        { key: "p95", label: "p95", value: metrics.latency_p95_ms },
        { key: "p99", label: "p99", value: metrics.latency_p99_ms },
      ] as const)
    : [];
  const latencyMax = Math.max(1, ...latencyRows.map((r) => r.value ?? 0));
  const hasLatency = latencyRows.some((r) => r.value !== null);

  return (
    <main className="metrics">
      <header className="page-header">
        <div className="page-header-titles">
          <h1>Metrics</h1>
          <p className="page-sub">
            Live answer-quality and cost telemetry. Every query is logged with its outcome, latency,
            and spend.
          </p>
        </div>
        <div className="page-header-actions">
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
        </div>
      </header>

      {error && (
        <p className="error" role="alert" style={{ marginBottom: "1.25rem" }}>
          {error}
        </p>
      )}

      <div className="stack">
        <section className="panel" aria-label="Overview">
          <div className="readout">
            {tiles.map((tile) => (
              <div key={tile.id} className="tile" data-testid={`tile-${tile.id}`}>
                <span className="tile-label">{tile.label}</span>
                <span className="tile-value">{tile.value}</span>
                {tile.foot && <span className="tile-foot">{tile.foot}</span>}
              </div>
            ))}
          </div>
        </section>

        <section className="panel" aria-labelledby="latency-heading">
          <div className="panel-header">
            <span className="panel-title" id="latency-heading">
              Latency distribution
            </span>
            <span className="panel-meta">milliseconds</span>
          </div>
          <div className="panel-body">
            {hasLatency ? (
              <div className="latency-chart">
                {latencyRows.map((row) => (
                  <div className="lat-row" key={row.key}>
                    <span className="lat-label">{row.label}</span>
                    <span className="lat-track">
                      <span
                        className={`lat-fill${row.key === "p99" ? " is-p99" : ""}`}
                        style={{ width: `${((row.value ?? 0) / latencyMax) * 100}%` }}
                      />
                    </span>
                    <span className="lat-value">{row.value !== null ? `${row.value} ms` : "n/a"}</span>
                  </div>
                ))}
              </div>
            ) : (
              <p className="lat-empty">No latency data in this window yet.</p>
            )}
          </div>
        </section>

        <section className="panel" aria-labelledby="recent-heading">
          <div className="panel-header">
            <span className="panel-title" id="recent-heading">
              Recent queries
            </span>
            <span className="panel-meta">last {queries.length}</span>
          </div>
          <div data-testid="recent-queries" className="panel-body flush">
            {queries.length === 0 ? (
              <p className="empty-state" style={{ padding: "1.75rem 1.05rem" }}>
                No queries yet
              </p>
            ) : (
              <table>
                <thead>
                  <tr>
                    <th>Query</th>
                    <th>Status</th>
                    <th className="num">Latency</th>
                    <th className="num">Cost</th>
                  </tr>
                </thead>
                <tbody>
                  {queries.map((q) => (
                    <tr key={q.id}>
                      <td>{truncate(q.query_text)}</td>
                      <td>
                        <span className={statusPill(q.status)}>{q.status}</span>
                      </td>
                      <td className="num">{q.latency_ms !== null ? `${q.latency_ms} ms` : "—"}</td>
                      <td className="num">{q.cost_usd !== null ? `$${q.cost_usd.toFixed(4)}` : "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </section>
      </div>
    </main>
  );
}
