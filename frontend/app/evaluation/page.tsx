"use client";

import { QuestionBrowser } from "../components/evaluation/QuestionBrowser";
import { RangePlot } from "../components/evaluation/RangePlot";
import { CategoryTable, JudgeTable, RetrievalTable, SystemsTable } from "../components/evaluation/tables";
import { Loading, Problem } from "../components/Waiting";
import { day, percent } from "../lib/format";
import type { Calibration, Results, Summary } from "../lib/results";
import { useSession } from "../lib/session";
import { useApi } from "../lib/useApi";

const MAIN = "agent";
/** The hardest comparison first. */
const RIVALS = { plain: "one plain search", "old-new-model": "the first version on the same model" };

function points(value: number): string {
  const rounded = Math.round(value * 100);
  return `${rounded > 0 ? "+" : ""}${rounded}`;
}

/** The change from one system to another, and whether it could be luck. */
function verdict(summary: Summary, from: string): string {
  const found = summary.comparisons.find((row) => row.from === from && row.to === MAIN);
  if (!found) return "";
  const range = `${points(found.difference)} points, ${points(found.low)} to ${points(found.high)}`;
  return found.low > 0 || found.high < 0 ? range : `${range}, so it could be luck`;
}

/** True when a gain differs from what a reader gets by subtracting the rounded shares on the chart. */
function looksOff({ comparisons, systems }: Summary): boolean {
  const shown = (id: string) => Math.round((systems.find((system) => system.id === id)?.right.value ?? 0) * 100);
  return comparisons.some(
    ({ from, to, difference }) =>
      to === MAIN && from in RIVALS && Math.round(difference * 100) !== shown(to) - shown(from),
  );
}

/** Wrong grades in the judge's table that let no bad answer pass and failed no good one. */
function slipsThatChangedNothing({ kinds, bad_answers_passed: bad, good_answers_failed: good }: Calibration): number {
  return kinds.reduce((sum, row) => sum + row.of - row.agreed, 0) - bad.count - good.count;
}

export default function EvaluationPage() {
  const { session, signIn } = useSession();
  const admin = session?.people.find((person) => person.is_admin);
  const { data, problem, loading, reload } = useApi<Results>("/results");
  const summary = data?.summary;
  const calibration = data?.calibration;
  const agent = summary?.systems.find((system) => system.id === MAIN);
  const plain = summary?.systems.find((system) => system.id === "plain");
  const first = summary?.systems.find((system) => system.id === "old-new-model");
  const otherSlips = calibration ? slipsThatChangedNothing(calibration) : 0;
  const retrieval = summary?.retrieval.test ?? summary?.retrieval.dev;

  return (
    <div className="screen evaluation">
      <header className="screen-head">
        <div>
          <h1>Evaluation</h1>
          {summary && (
            <p>
              {summary.questions.test} questions that were kept back while building. Each one was written with the
              sentence that answers it, or as a question that has no answer. Results from {day(summary.made_at)}.
            </p>
          )}
        </div>
      </header>
      {loading && <Loading />}
      {problem && <Problem text={problem} onRetry={reload} />}
      {data && !summary && <p className="nothing">No results yet. Run `make eval` to make them.</p>}

      {summary && agent && plain && (
        <>
          <section>
            <h2>
              The agent gets {percent(agent.right.value)} right. One plain search gets {percent(plain.right.value)}
              {first && `, and the first version of this project ${percent(first.right.value)}`}.
            </h2>
            <RangePlot systems={summary.systems} highlight={MAIN} />
            <ul className="readings">
              {Object.entries(RIVALS).map(([id, name]) => {
                const found = verdict(summary, id);
                return (
                  found && (
                    <li key={id}>
                      <b>Against {name}:</b> {found}.
                    </li>
                  )
                );
              })}
            </ul>
            <p className="note">
              All three use the same model.
              {looksOff(summary) &&
                " The gains are worked out before rounding, so they can be a point off from the chart."}
            </p>
          </section>
          <section>
            <h2>In numbers</h2>
            <SystemsTable systems={summary.systems} />
            <p className="note">
              The first version was timed on {summary.systems[0].timed} of the questions, one after another. On
              gpt-4o-mini half of those were quick because it asked a question back or gave up. The ones it answered
              took much longer.
            </p>
          </section>
          <section>
            <h2>By kind of question</h2>
            <CategoryTable summary={summary} />
          </section>
        </>
      )}

      {retrieval && (
        <section>
          <h2>What each part of search adds</h2>
          <p className="lead">
            One search, no answer written. “Evidence found” is the share of needed passages in what the agent gets back.
            Parts that did not earn their place were left out.
          </p>
          <RetrievalTable rows={retrieval} />
        </section>
      )}

      {calibration && (
        <section>
          <h2>Can the judge be trusted?</h2>
          <p className="lead">
            Another model, {calibration.judge}, grades the answers. Here it graded answers whose right grade is known,
            because a rule built them. It passed {calibration.bad_answers_passed.count} of{" "}
            {calibration.bad_answers_passed.of} bad answers and failed {calibration.good_answers_failed.count} of{" "}
            {calibration.good_answers_failed.of} good ones, which include refusals that were right.
            {otherSlips > 0 && ` ${otherSlips} more got the wrong grade without changing who passed.`}
          </p>
          <JudgeTable calibration={calibration} />
          <p className="note">
            {calibration.people.labels > 0
              ? `On ${calibration.people.labels} answers graded by a person, the judge agreed ${percent(calibration.people.agreement ?? 0)} of the time (kappa ${calibration.people.kappa}).`
              : "No person has graded answers yet, so how well the judge agrees with people is not known."}
          </p>
        </section>
      )}

      {summary && (
        <section>
          <h2>What this does not show</h2>
          <ul className="limits">
            <li>
              A model drafted the questions and their labels. Rules and a second model checked them, and no person did.
            </li>
            <li>
              The questions avoid the words of the page on purpose, which makes keyword search look worse than it is.
            </li>
            <li>
              The handbook is public. This project decided who may open what, so the access tiers are not GitLab&apos;s.
            </li>
            <li>Nobody has used this at work. There is no evidence here about real traffic or real users.</li>
          </ul>
        </section>
      )}

      {summary && (
        <section>
          <h2>Every question and answer</h2>
          {session?.user?.is_admin ? (
            <QuestionBrowser systems={summary.systems} />
          ) : (
            <>
              <p className="lead">
                What each system answered, and why the judge passed it or not. Some answers quote pages that{" "}
                {session?.user?.name} can&apos;t open, so only the admin can see them.
              </p>
              {admin && (
                <button type="button" onClick={() => void signIn(admin.id)}>
                  Look at them as {admin.name}
                </button>
              )}
            </>
          )}
        </section>
      )}
    </div>
  );
}
