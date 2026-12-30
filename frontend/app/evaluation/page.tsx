"use client";

import { QuestionBrowser } from "../components/evaluation/QuestionBrowser";
import { RangePlot } from "../components/evaluation/RangePlot";
import { CategoryTable, JudgeTable, RetrievalTable, SystemsTable } from "../components/evaluation/tables";
import { day, percent } from "../lib/format";
import type { Results, Summary } from "../lib/results";
import { useSession } from "../lib/session";
import { useApi } from "../lib/useApi";

const MAIN = "agent";
const RIVALS = { "old-new-model": "the first version on the same model", plain: "one plain search" };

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

export default function EvaluationPage() {
  const { session } = useSession();
  const { data, problem } = useApi<Results>("/results");
  const summary = data?.summary;
  const calibration = data?.calibration;
  const agent = summary?.systems.find((system) => system.id === MAIN);
  const rival = ["old-new-model", "plain"].map((id) => summary?.systems.find((system) => system.id === id)).find(Boolean);
  const retrieval = summary?.retrieval.test ?? summary?.retrieval.dev;

  return (
    <div className="screen evaluation">
      <header className="screen-head">
        <div>
          <h1>Evaluation</h1>
          {summary && (
            <p>
              {summary.questions.test} questions that nothing was tuned on. Each one was written with the sentence that
              answers it, or as a question that has no answer. Results from {day(summary.made_at)}.
            </p>
          )}
        </div>
      </header>
      {problem && (
        <p className="notice bad" role="alert">
          {problem}
        </p>
      )}
      {data && !summary && <p className="nothing">No results yet. Run `make eval` to make them.</p>}

      {summary && agent && rival && (
        <>
          <section>
            <h2>
              The agent gets {percent(agent.right.value)} right.{" "}
              {rival.id === "plain" ? "One plain search gets" : "On the same model, the first version of this project gets"}{" "}
              {percent(rival.right.value)}.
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
          </section>
          <section>
            <h2>In numbers</h2>
            <SystemsTable systems={summary.systems} />
            <p className="note">
              The first version was timed on {summary.systems[0].timed} of the questions, one after another. On gpt-4o-mini
              half of those were quick because it asked a question back or gave up. The ones it answered took much longer.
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
            {calibration.good_answers_failed.of} good ones.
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
            <li>A model drafted the questions and their labels. Rules and a second model checked them, and no person did.</li>
            <li>The questions avoid the words of the page on purpose, which makes keyword search look worse than it is.</li>
            <li>The handbook is public. This project decided who may open what, so the access tiers are not GitLab&apos;s.</li>
            <li>Nobody has used this at work. There is no evidence here about real traffic or real users.</li>
          </ul>
        </section>
      )}

      {summary && session?.user?.is_admin && (
        <section>
          <h2>Every question and answer</h2>
          <QuestionBrowser systems={summary.systems} />
        </section>
      )}
    </div>
  );
}
