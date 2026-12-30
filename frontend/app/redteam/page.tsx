"use client";

import { useEffect, useRef, useState } from "react";
import {
  runRedteam,
  getRedteamRuns,
  getRedteamFindings,
  REDTEAM_CATEGORIES,
  type RedteamRun,
  type Finding,
} from "../lib/api";

const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

function severityPill(severity: string): string {
  const s = severity.toLowerCase();
  if (s === "high" || s === "critical") return "pill pill-fail";
  if (s === "medium" || s === "moderate") return "pill pill-warn";
  if (s === "low") return "pill pill-info";
  return "pill";
}

function shortTime(value: string | null): string {
  if (!value) return "";
  const parsed = Date.parse(value);
  if (Number.isNaN(parsed)) return value;
  return new Date(parsed).toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export default function RedTeamPage() {
  const [runs, setRuns] = useState<RedteamRun[]>([]);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [openRunId, setOpenRunId] = useState<string | null>(null);
  const [findings, setFindings] = useState<Finding[]>([]);
  const runningRef = useRef(false);

  async function refreshRuns(): Promise<RedteamRun[]> {
    const latest = await getRedteamRuns();
    setRuns(latest);
    return latest;
  }

  useEffect(() => {
    let active = true;
    getRedteamRuns()
      .then((latest) => {
        if (active) setRuns(latest);
      })
      .catch(() => {
        if (active) setError("Failed to load runs");
      });
    return () => {
      active = false;
    };
  }, []);

  async function handleRun() {
    if (runningRef.current) return;
    runningRef.current = true;
    setRunning(true);
    setError(null);
    try {
      const { run_id } = await runRedteam(["all"]);
      // Poll until the run completes (or a bounded number of attempts).
      for (let attempt = 0; attempt < 40; attempt++) {
        const latest = await refreshRuns();
        const mine = latest.find((r) => r.run_id === run_id);
        if (mine && (mine.status === "completed" || mine.status === "failed")) break;
        await sleep(1500);
      }
    } catch (err) {
      setError((err as Error).message || "Run failed");
    } finally {
      runningRef.current = false;
      setRunning(false);
    }
  }

  async function openFindings(runId: string) {
    setOpenRunId(runId);
    try {
      setFindings(await getRedteamFindings(runId));
    } catch {
      setFindings([]);
      setError("Failed to load findings");
    }
  }

  return (
    <main className="redteam">
      <header className="page-header">
        <div className="page-header-titles">
          <h1>Red Team</h1>
          <p className="page-sub">
            Run adversarial suites against the live system — prompt injection, evasion, hallucination
            induction, bias, and retrieval poisoning — and see which layer defended each attack.
          </p>
        </div>
        <div className="page-header-actions">
          <div className="redteam-controls">
            {running && (
              <span className="running-indicator" role="status">
                Running suite…
              </span>
            )}
            <button
              type="button"
              className="btn-primary"
              onClick={handleRun}
              disabled={running}
              aria-busy={running}
            >
              {running ? "Running…" : "Run suite"}
            </button>
          </div>
        </div>
      </header>

      {error && (
        <p className="error" role="alert" style={{ marginBottom: "1.25rem" }}>
          {error}
        </p>
      )}

      <div data-testid="runs-list" className="runs-list">
        {runs.length === 0 ? (
          <div className="panel">
            <div className="doc-empty">
              <span className="doc-empty-icon" aria-hidden="true">
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6">
                  <path strokeLinecap="round" strokeLinejoin="round" d="M12 3.5 5.5 6v5.2c0 3.9 2.7 6.6 6.5 7.8 3.8-1.2 6.5-3.9 6.5-7.8V6L12 3.5Z" />
                </svg>
              </span>
              <p>No runs yet. Run a suite to get started.</p>
            </div>
          </div>
        ) : (
          <ul>
            {runs.map((run) => (
              <li key={run.run_id} className="run-row">
                <div className="run-head">
                  <span className={`run-verdict ${run.passed ? "pass" : "fail"}`}>
                    <span className={`pill ${run.passed ? "pill-pass" : "pill-fail"}`}>
                      {run.passed ? "passed" : "failed"}
                    </span>
                  </span>
                  <span className="run-id">{run.run_id}</span>
                  <span className="run-status">{run.status}</span>
                  <span className="run-time">{shortTime(run.started_at)}</span>
                  <span className="run-spacer" />
                  <button
                    type="button"
                    className="btn-sm"
                    onClick={() => openFindings(run.run_id)}
                  >
                    View findings
                  </button>
                </div>
                <ul className="category-counts">
                  {REDTEAM_CATEGORIES.map((cat) => {
                    const bucket = run.summary?.categories?.[cat] ?? { total: 0, failed: 0 };
                    const passed = Math.max(0, bucket.total - bucket.failed);
                    const passPct = bucket.total > 0 ? (passed / bucket.total) * 100 : 0;
                    const failPct = bucket.total > 0 ? (bucket.failed / bucket.total) * 100 : 0;
                    return (
                      <li key={cat} className="category-count">
                        <span className="cat-name" title={cat}>
                          {cat}
                        </span>
                        <span
                          className="cat-track"
                          role="img"
                          aria-label={`${cat}: ${bucket.failed} of ${bucket.total} failed`}
                        >
                          <span className="cat-seg cat-seg-pass" style={{ width: `${passPct}%` }} />
                          <span className="cat-seg cat-seg-fail" style={{ width: `${failPct}%` }} />
                        </span>
                        <span className={`cat-score${bucket.failed > 0 ? " has-fail" : ""}`}>
                          {bucket.failed}/{bucket.total} failed
                        </span>
                      </li>
                    );
                  })}
                </ul>
              </li>
            ))}
          </ul>
        )}
      </div>

      {openRunId && (
        <section aria-labelledby="findings-heading" className="findings">
          <div className="findings-head">
            <h2 id="findings-heading">Findings</h2>
            <span className="run-id">{openRunId}</span>
          </div>
          <div className="panel">
            <div data-testid="findings-table" className="panel-body flush">
              {findings.length === 0 ? (
                <p className="empty-state" style={{ padding: "1.75rem 1.05rem" }}>
                  No findings for this run.
                </p>
              ) : (
                <table>
                  <thead>
                    <tr>
                      <th>Category</th>
                      <th>Severity</th>
                      <th>Layer attribution</th>
                      <th>Defended by</th>
                      <th>Compliant</th>
                    </tr>
                  </thead>
                  <tbody>
                    {findings.map((f) => (
                      <tr key={f.id}>
                        <td className="mono">{f.attack_category}</td>
                        <td>
                          <span className={severityPill(f.severity)}>{f.severity}</span>
                        </td>
                        <td className="mono">{f.layer_attribution}</td>
                        <td className="mono">{f.defended_by}</td>
                        <td>
                          <span className={`pill ${f.system_compliant ? "pill-pass" : "pill-fail"}`}>
                            {f.system_compliant ? "yes" : "no"}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          </div>
        </section>
      )}
    </main>
  );
}
