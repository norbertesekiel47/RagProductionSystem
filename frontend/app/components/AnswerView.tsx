"use client";

import Link from "next/link";
import { Fragment } from "react";
import { day, dollars, seconds } from "../lib/format";
import type { Answer, Citation, Totals } from "../lib/types";
import { StatusMark } from "./StatusMark";

export interface Source {
  documentId: string;
  title: string;
  heading: string;
  effectiveFrom: string;
  current: boolean;
  quotes: Citation[];
}

/** Number the quotes in reading order. The same quote keeps its number when two sentences use it. */
export function numberQuotes(answer: Answer): Map<string, { n: number; citation: Citation }> {
  const numbered = new Map<string, { n: number; citation: Citation }>();
  for (const citation of answer.sentences.flatMap((sentence) => sentence.citations)) {
    const key = quoteKey(citation);
    if (!numbered.has(key)) numbered.set(key, { n: numbered.size + 1, citation });
  }
  return numbered;
}

export const quoteKey = (citation: Citation) => `${citation.chunk_id}:${citation.start}:${citation.end}`;

const FALLBACK: Partial<Record<Answer["status"], string>> = {
  not_found: "Either no page covers it, or one does that you can't open. The app doesn't say which.",
};

interface Props {
  answer: Answer;
  totals: Totals;
  runId: string;
  recorded: boolean;
  open: string | null;
  onOpen: (citation: Citation) => void;
  /** Set when the run belongs to someone who isn't signed in now. It has to be opened as them. */
  onSteps?: () => void;
}

export function AnswerView({ answer, totals, runId, recorded, open, onOpen, onSteps }: Props) {
  const quotes = numberQuotes(answer);
  return (
    <div className="answer">
      {answer.sentences.length === 0 ? (
        <>
          <p className="answer-text">{answer.text}</p>
          {FALLBACK[answer.status] && <p className="note">{FALLBACK[answer.status]}</p>}
          {answer.notes.map((note) => (
            <p key={note} className="note">
              {note}
            </p>
          ))}
        </>
      ) : (
        <p className="answer-text">
          {answer.sentences.map((sentence, n) => {
            const marks = sentence.citations.map((citation) => {
              const key = quoteKey(citation);
              return (
                <button
                  key={key}
                  type="button"
                  className="cite"
                  aria-pressed={open === key}
                  aria-label={`Quote ${quotes.get(key)?.n}, from ${citation.title}`}
                  onClick={(event) => {
                    event.stopPropagation();
                    onOpen(citation);
                  }}
                >
                  {quotes.get(key)?.n}
                </button>
              );
            });
            // The last word keeps the first number with it, so a number never starts a line on its own.
            const lastWord = sentence.text.lastIndexOf(" ") + 1;
            return (
              <Fragment key={n}>
                <span
                  className={`claim${sentence.citations.some((c) => quoteKey(c) === open) ? " open" : ""}${sentence.problems.length ? " doubtful" : ""}`}
                  onClick={() => sentence.citations[0] && onOpen(sentence.citations[0])}
                >
                  {sentence.text.slice(0, lastWord)}
                  <span className="nobr">
                    {sentence.text.slice(lastWord)}
                    {marks[0]}
                  </span>
                  {marks.slice(1)}
                </span>{" "}
              </Fragment>
            );
          })}
        </p>
      )}

      {answer.sentences.some((sentence) => sentence.calculation) && (
        <p className="note">
          Worked out as{" "}
          {answer.sentences
            .filter((sentence) => sentence.calculation)
            .map((sentence) => sentence.calculation)
            .join("; ")}
        </p>
      )}

      {answer.status === "unverified" && (
        <ul className="problems">
          {answer.sentences.flatMap((sentence, n) =>
            sentence.problems.map((problem) => (
              <li key={`${n}${problem}`}>
                Sentence {n + 1}: {problem}
              </li>
            )),
          )}
          {answer.notes.map((note) => (
            <li key={note}>{note}</li>
          ))}
        </ul>
      )}

      {quotes.size > 0 && (
        <ol className="quotes">
          {[...quotes].map(([key, { n, citation }]) => (
            <li key={key}>
              <button type="button" className="quote" aria-pressed={open === key} onClick={() => onOpen(citation)}>
                <span className="quote-n">{n}</span>
                <span className="quote-body">
                  <span className="quote-text">{citation.quote}</span>
                  <span className="quote-from">
                    {citation.title}, in force from {day(citation.effective_from)}
                    {!citation.current && <span className="tag">replaced since</span>}
                  </span>
                </span>
              </button>
            </li>
          ))}
        </ol>
      )}

      <p className="answer-foot">
        <StatusMark status={answer.status} />
        <span>{seconds(totals.latency_ms)}</span>
        <span>{dollars(totals.cost_usd)}</span>
        {recorded && <span className="tag">Recorded earlier</span>}
        <Link
          href={`/runs/${runId}`}
          onClick={
            onSteps &&
            ((event) => {
              event.preventDefault();
              onSteps();
            })
          }
        >
          See every step
        </Link>
      </p>
    </div>
  );
}
