"use client";

import Link from "next/link";
import { StatusMark } from "../components/StatusMark";
import { ago, dollars, seconds } from "../lib/format";
import { useSession } from "../lib/session";
import type { RunSummary } from "../lib/types";
import { useApi } from "../lib/useApi";

const MODES: Record<string, string> = { agent: "Agent", plain: "Plain", search: "Search only" };

export default function RunsPage() {
  const { session } = useSession();
  const { data, problem } = useApi<{ runs: RunSummary[] }>("/runs");
  const user = session?.user;

  return (
    <div className="screen">
      <header className="screen-head">
        <div>
          <h1>Runs</h1>
          <p>
            {user?.is_admin ? "Every question anyone asked. " : `Every question ${user?.name ?? "this person"} asked. `}
            Open one to see what the agent searched for, what it read and what each step cost.
          </p>
        </div>
      </header>
      {problem && (
        <p className="notice bad" role="alert">
          {problem}
        </p>
      )}
      {data?.runs.length === 0 && (
        <p className="nothing">
          No questions yet. <Link href="/">Ask one</Link> and it shows up here.
        </p>
      )}
      {data && data.runs.length > 0 && (
        <table className="run-list">
          <thead>
            <tr>
              <th scope="col">Question</th>
              {user?.is_admin && <th scope="col">Asked by</th>}
              <th scope="col">Result</th>
              <th scope="col">Way</th>
              <th scope="col" className="num">
                Steps
              </th>
              <th scope="col" className="num">
                Time
              </th>
              <th scope="col" className="num">
                Cost
              </th>
              <th scope="col">When</th>
            </tr>
          </thead>
          <tbody>
            {data.runs.map((run) => (
              <tr key={run.id}>
                <td>
                  <Link href={`/runs/${run.id}`}>{run.question}</Link>
                </td>
                {user?.is_admin && <td data-label="Asked by">{run.asked_by}</td>}
                <td data-label="Result">
                  <StatusMark status={run.status} />
                </td>
                <td data-label="Way">
                  {MODES[run.mode] ?? run.mode}
                  {run.recorded && ", recorded"}
                </td>
                <td data-label="Steps" className="num">
                  {run.steps}
                </td>
                <td data-label="Time" className="num">
                  {seconds(run.latency_ms)}
                </td>
                <td data-label="Cost" className="num">
                  {dollars(run.cost_usd)}
                </td>
                <td data-label="When">{ago(run.created_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
