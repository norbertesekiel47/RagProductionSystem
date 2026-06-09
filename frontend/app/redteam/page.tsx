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
      <h1>Red Team</h1>

      <div className="redteam-controls">
        <button type="button" onClick={handleRun} disabled={running} aria-busy={running}>
          {running ? "Running…" : "Run suite"}
        </button>
        {running && (
          <span className="running-indicator" role="status">
            Running red-team suite…
          </span>
        )}
      </div>

      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}

      <div data-testid="runs-list" className="runs-list">
        {runs.length === 0 ? (
          <p className="empty-state">No runs yet. Run a suite to get started.</p>
        ) : (
          <ul>
            {runs.map((run) => (
              <li key={run.run_id} className="run-row">
                <div className="run-head">
                  <span className="run-status">{run.status}</span>
                  <span className="run-time">{run.started_at ?? ""}</span>
                  <span className={`run-verdict ${run.passed ? "pass" : "fail"}`}>
                    {run.passed ? "passed" : "failed"}
                  </span>
                  <button type="button" onClick={() => openFindings(run.run_id)}>
                    View findings
                  </button>
                </div>
                <ul className="category-counts">
                  {REDTEAM_CATEGORIES.map((cat) => {
                    const bucket = run.summary?.categories?.[cat] ?? { total: 0, failed: 0 };
                    return (
                      <li key={cat} className="category-count">
                        <span className="cat-name">{cat}</span>: {bucket.failed}/{bucket.total} failed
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
          <h2 id="findings-heading">Findings for run {openRunId}</h2>
          <div data-testid="findings-table">
            {findings.length === 0 ? (
              <p className="empty-state">No findings for this run.</p>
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
                      <td>{f.attack_category}</td>
                      <td>{f.severity}</td>
                      <td>{f.layer_attribution}</td>
                      <td>{f.defended_by}</td>
                      <td>{f.system_compliant ? "yes" : "no"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </section>
      )}
    </main>
  );
}
