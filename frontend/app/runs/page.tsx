"use client";

import Link from "next/link";
import { StatusMark } from "../components/StatusMark";
import { Loading, Problem } from "../components/Waiting";
import { ago, dollars, seconds } from "../lib/format";
import { useSession } from "../lib/session";
import type { RunSummary } from "../lib/types";
import { useApi } from "../lib/useApi";

const MODES: Record<string, string> = { agent: "Agent", plain: "One search", search: "Search only" };

export default function RunsPage() {
  const { session } = useSession();
  const { data, problem, loading, reload } = useApi<{ runs: RunSummary[] }>("/runs");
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
      {loading && <Loading />}
      {problem && <Problem text={problem} onRetry={reload} />}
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
              <th scope="col">Answered by</th>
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
                <td data-label="Answered by">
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
                <td data-label="When" className="when">{ago(run.created_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
