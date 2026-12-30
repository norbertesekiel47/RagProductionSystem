"use client";

import { useMemo, useState } from "react";
import { CATEGORY, type QuestionResult, type SystemResult } from "../../lib/results";
import { useApi } from "../../lib/useApi";
import { CheckIcon, WarnIcon } from "../icons";

const VERDICT: Record<string, string> = {
  correct: "Correct",
  partial: "Partly right",
  wrong: "Wrong",
  refused: "Refused",
  ungraded: "Not graded",
};

/** Every test question with every answer. The admin alone sees it, because answers quote restricted pages. */
export function QuestionBrowser({ systems }: { systems: SystemResult[] }) {
  const { data } = useApi<{ questions: QuestionResult[] }>("/results/questions");
  const [category, setCategory] = useState("");
  const [onlyMissed, setOnlyMissed] = useState(true);
  const main = systems[systems.length - 1].id;

  const shown = useMemo(
    () =>
      (data?.questions ?? []).filter(
        (item) =>
          (!category || item.category === category) &&
          (!onlyMissed || (item.answers[main] ?? []).some((answer) => !answer.right)),
      ),
    [data, category, onlyMissed, main],
  );

  return (
    <div className="questions">
      <div className="filters">
        <label className="inline">
          Kind
          <select value={category} onChange={(event) => setCategory(event.target.value)}>
            <option value="">All</option>
            {Object.entries(CATEGORY).map(([key, label]) => (
              <option key={key} value={key}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label className="inline">
          <input type="checkbox" checked={onlyMissed} onChange={(event) => setOnlyMissed(event.target.checked)} />
          Only the ones the agent missed
        </label>
        <span className="note">{shown.length} shown</span>
      </div>
      {shown.map((item) => (
        <details key={item.id}>
          <summary>{item.question}</summary>
          <p>
            <b>Reference:</b> {item.reference || "There is no answer. It should say so."}
          </p>
          {systems.map((system) => {
            const answer = item.answers[system.id]?.[0];
            if (!answer) return null;
            return (
              <div key={system.id} className="given">
                <span className={`status ${answer.right ? "good" : "warn"}`}>
                  {answer.right ? <CheckIcon /> : <WarnIcon />}
                  {VERDICT[answer.verdict] ?? answer.verdict}
                </span>
                <b>
                  {system.name}, {system.model}
                </b>
                <p>{answer.text}</p>
                <p className="note">{answer.reason}</p>
              </div>
            );
          })}
        </details>
      ))}
    </div>
  );
}
