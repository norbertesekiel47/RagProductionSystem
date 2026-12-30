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

/** A quote from a table has its cells between bars. They are signs of the source, not words. */
const readable = (quote: string) => quote.replace(/^\s*\|\s*|\s*\|\s*$/g, "").replace(/\s*\|\s*/g, " · ");

const CLOSED_OR_NONE = "Either no page covers it, or one does that you can't open. The app doesn't say which.";
const NONE = "You can open every page, and none seems to cover it.";

/** How many of a sentence's numbers stay on one line with its last word. More than this could be wider than a phone. */
const TOGETHER = 5;

interface Props {
  answer: Answer;
  totals: Totals;
  runId: string;
  recorded: boolean;
  open: string | null;
  onOpen: (citation: Citation) => void;
  /** The id of whoever was asked, when that is not the person who is signed in. The run is then read as them. */
  as?: string;
  /** Something above this answer says why nothing was found. */
  explained?: boolean;
  /** Whoever was asked can open every page, so none can be hidden from them. */
  opensAll?: boolean;
}

const EXPLAINED = "This answer never says that such a page exists. Only the note above does, because it has seen both.";

export function AnswerView({ answer, totals, runId, recorded, open, onOpen, as, explained, opensAll }: Props) {
  const quotes = numberQuotes(answer);
  return (
    <div className="answer">
      {answer.sentences.length === 0 ? (
        <>
          <p className="answer-text">{answer.text}</p>
          {answer.status === "not_found" && (
            <p className="note">{explained ? EXPLAINED : opensAll ? NONE : CLOSED_OR_NONE}</p>
          )}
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
            // The last word keeps the numbers with it, so that none of them starts a line on its own.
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
                    {marks.slice(0, TOGETHER)}
                  </span>
                  {marks.slice(TOGETHER)}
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
                  <span className="quote-text">{readable(citation.quote)}</span>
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
        <Link href={`/runs/${runId}${as ? `?as=${as}` : ""}`}>See every step</Link>
      </p>
    </div>
  );
}
