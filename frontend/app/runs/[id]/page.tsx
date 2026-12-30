"use client";

import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { BackIcon } from "../../components/icons";
import { StatusMark } from "../../components/StatusMark";
import { describe } from "../../components/Steps";
import { Loading, Problem } from "../../components/Waiting";
import { pagePath } from "../../lib/api";
import { day, dollars, opening, plural, seconds } from "../../lib/format";
import type { Hit, Run, TraceStep } from "../../lib/types";
import { useSession } from "../../lib/session";
import { useApi } from "../../lib/useApi";
import { useStartAtTop } from "../../lib/useStartAtTop";
import { useTitle } from "../../lib/useTitle";

interface FoundHit {
  chunk_id: string;
  score: number;
  ranks: Record<string, number>;
}

const hitsOf = (step: TraceStep) => (Array.isArray(step.output.hits) ? (step.output.hits as FoundHit[]) : []);

/** The stored step holds passage ids. Put the passages back, so it can be described like a live one. */
function asLive(step: TraceStep, run: Run) {
  const hits = hitsOf(step).flatMap((hit) => {
    const passage = run.passages[hit.chunk_id];
    return passage ? [{ ...passage, snippet: passage.body.slice(0, 220) } as Hit] : [];
  });
  const error = typeof step.output.error === "string" && step.name !== "calculate" ? step.output.error : null;
  return { ...step, tokens: step.input_tokens + step.output_tokens, hits, error };
}

export default function RunPage() {
  // The address can name the person whose run it is, and it is only known in the browser.
  return (
    <Suspense>
      <OneRun />
    </Suspense>
  );
}

function OneRun() {
  const { id } = useParams<{ id: string }>();
  useStartAtTop(id);
  const { session, signIn } = useSession();
  const as = useSearchParams().get("as") ?? undefined;
  // Someone else's half of a comparison. It is read as them, and the person who is signed in stays the same.
  const owner = as === session?.user?.id ? undefined : session?.people.find((person) => person.id === as);
  const { data: run, problem, missing, loading, reload } = useApi<Run>(`/runs/${id}`, owner?.id);
  useTitle(missing ? "Not found" : run?.question);
  const [picked, setPicked] = useState<number | null>(null);

  if (!run)
    return (
      <div className="screen">
        <Link className="back" href="/runs">
          <BackIcon />
          All runs
        </Link>
        {loading && <Loading />}
        {problem && <Problem text={problem} onRetry={missing ? undefined : reload} />}
      </div>
    );

  const end = Math.max(run.latency_ms, ...run.steps.map((step) => step.started_ms + step.duration_ms), 1);
  const firstSearch = run.steps.findIndex((step) => step.kind === "tool");
  const open = picked ?? Math.max(0, firstSearch);

  return (
    <div className="screen">
      <Link className="back" href="/runs">
        <BackIcon />
        All runs
      </Link>
      {owner && (
        <div className="notice problem run-owner">
          <p>
            This run is {owner.name}&apos;s, and it is opened as {owner.name}. You are still {session?.user?.name}.
          </p>
          <button type="button" onClick={() => void signIn(owner.id)}>
            Go on as {owner.name}
          </button>
        </div>
      )}
      <header className="run-head">
        <h1>{run.question}</h1>
        <p className="run-answer">{run.answer.text}</p>
        <dl className="facts">
          <div>
            <dt>Result</dt>
            <dd>
              <StatusMark status={run.status} />
            </dd>
          </div>
          <div>
            <dt>Asked by</dt>
            <dd>
              {run.asked_by}, {run.asked_by_title.toLowerCase()}
            </dd>
          </div>
          <div>
            <dt>Time</dt>
            <dd>{seconds(run.latency_ms)}</dd>
          </div>
          <div>
            <dt>Cost</dt>
            <dd>{dollars(run.cost_usd)}</dd>
          </div>
          <div>
            <dt>Tokens</dt>
            <dd>
              {run.input_tokens.toLocaleString("en-US")} in, {run.output_tokens.toLocaleString("en-US")} out
            </dd>
          </div>
          <div>
            <dt>Model</dt>
            <dd>
              {run.model}
              {run.recorded && " (recorded earlier)"}
            </dd>
          </div>
        </dl>
      </header>

      <div className="trace">
        <ol className="bars" aria-label="Steps">
          {run.steps.map((step, n) => {
            const { did, result } = describe(asLive(step, run), false);
            return (
              <li key={step.n}>
                <button type="button" aria-pressed={open === n} onClick={() => setPicked(n)}>
                  <span className="bar-label">{did}</span>
                  <span className="bar-result">{result}</span>
                  <span className="bar-time">{seconds(step.duration_ms)}</span>
                  <span className="bar-track" aria-hidden="true">
                    <span
                      className={`bar ${step.kind}`}
                      style={{
                        left: `${(100 * step.started_ms) / end}%`,
                        width: `max(3px, ${(100 * step.duration_ms) / end}%)`,
                      }}
                    />
                  </span>
                </button>
              </li>
            );
          })}
        </ol>
        {run.steps[open] && <StepDetail step={run.steps[open]} run={run} links={!owner} />}
      </div>
    </div>
  );
}

/** `links` is false when the pages are open to the run's owner and may not be to the person who is signed in. */
function StepDetail({ step, run, links }: { step: TraceStep; run: Run; links: boolean }) {
  const hits = hitsOf(step);
  const rest = Object.fromEntries(Object.entries(step.output).filter(([key]) => key !== "hits"));
  return (
    <section className="step-detail" aria-label="The chosen step">
      <h2>{step.kind === "model" ? "Model call" : step.kind === "check" ? "Check" : step.name.replace("_", " ")}</h2>
      <p className="note">
        Started {seconds(step.started_ms)} in, took {seconds(step.duration_ms)}
        {step.input_tokens + step.output_tokens > 0 &&
          `, ${step.input_tokens.toLocaleString("en-US")} tokens in and ${step.output_tokens.toLocaleString("en-US")} out, ${dollars(step.cost_usd)}`}
      </p>
      <h3>Given</h3>
      <pre>{JSON.stringify(step.input, null, 2)}</pre>
      {(Object.keys(rest).length > 0 || hits.length === 0) && (
        <>
          <h3>Gave back</h3>
          <pre>{JSON.stringify(rest, null, 2)}</pre>
        </>
      )}
      {hits.length > 0 && (
        <>
          <h3>{plural(hits.length, "passage")}</h3>
          <ol className="hits">
            {hits.map((hit) => {
              const passage = run.passages[hit.chunk_id];
              return (
                <li key={hit.chunk_id}>
                  {passage ? (
                    <>
                      {links ? (
                        <Link href={`/pages/${pagePath(passage.document_id)}`}>{passage.heading}</Link>
                      ) : (
                        <b>{passage.heading}</b>
                      )}
                      <p>{opening(passage.body)}</p>
                      <small>
                        In force from {day(passage.effective_from)}
                        {Object.entries(hit.ranks ?? {}).map(([name, rank]) => `, ${name} rank ${rank}`)}
                      </small>
                    </>
                  ) : (
                    <p className="note">You can&apos;t open this passage.</p>
                  )}
                </li>
              );
            })}
          </ol>
        </>
      )}
    </section>
  );
}
