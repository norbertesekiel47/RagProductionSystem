"use client";

import { reach } from "../lib/format";
import { gaps, partner, type Exchange, type Turn } from "../lib/turns";
import type { Citation, Person, Session } from "../lib/types";
import { AnswerView } from "./AnswerView";
import { Difference } from "./Difference";
import { Reach } from "./Reach";
import { Steps, stepSummary } from "./Steps";
import { AskAgain } from "./Waiting";

interface Props {
  exchange: Exchange;
  session: Session;
  /** The newest question offers to ask someone else, once nothing is running. */
  offers: boolean;
  /** Which quote of which turn is open in the reading pane. */
  open: { turn: number | null; key: string | null } | null;
  onOpen: (turn: Turn, citation: Citation) => void;
  onAskAs: (person: Person, turn: Turn) => void;
}

/** "security engineer": the title up to its first comma, to stand inside a sentence. */
const role = (person: Person) => person.title.split(",")[0].toLowerCase();

/** One question and everyone's answer to it, side by side where there is room. */
export function ExchangeView({ exchange, session, offers, open, onOpen, onAskAs }: Props) {
  const { question, turns } = exchange;
  const several = turns.length > 1;
  const quoted = [
    ...new Map(turns.flatMap((turn) => Object.values(turn.pages)).map((page) => [page.id, page])).values(),
  ];
  const last = turns[turns.length - 1];
  const next = offers ? partner(turns, session.people, session.library) : undefined;
  const others = session.people.filter((person) => !turns.some((turn) => turn.person.id === person.id));
  const kept = new Set(gaps(turns).flatMap((gap) => (gap.pages.length > 0 ? [gap.person.id] : [])));

  return (
    <article className="exchange">
      <h2>{question}</h2>
      {several && <Difference turns={turns} />}
      <div className={`answers${several ? " several" : ""}`}>
        {turns.map((turn) => (
          <section
            key={turn.key}
            id={`turn-${turn.key}`}
            className="turn"
            aria-label={`Asked as ${turn.person.name}`}
            tabIndex={-1}
          >
            <div className="asker">
              <span className="badge on" aria-hidden="true">
                {turn.person.name[0]}
              </span>
              <p>
                {turn.person.name}, {turn.person.title.toLowerCase()}. Can open{" "}
                {reach(turn.person.groups, session.library)}.
              </p>
              {turn.mode === "plain" && <span className="tag">One search</span>}
              {several && <Reach person={turn.person} library={session.library} quoted={quoted} />}
            </div>
            {turn.state === "running" && <Steps steps={turn.steps} />}
            {turn.state === "failed" && (
              <div className="notice warn problem">
                <p>{turn.error}</p>
                <AskAgain notBefore={turn.notBefore} onClick={() => onAskAs(turn.person, turn)} />
              </div>
            )}
            {turn.answer && (
              <>
                <AnswerView
                  answer={turn.answer}
                  totals={turn.answer.totals}
                  runId={turn.runId}
                  recorded={turn.recorded}
                  open={open?.turn === turn.key ? open.key : null}
                  onOpen={(citation) => onOpen(turn, citation)}
                  as={turn.person.id === session.user?.id ? undefined : turn.person.id}
                  explained={kept.has(turn.person.id)}
                  opensAll={session.library.every((shelf) => turn.person.groups.includes(shelf.name))}
                />
                <details className="trail" open={turn.answer.status === "search_only"}>
                  <summary>How it got there: {stepSummary(turn.steps)}</summary>
                  <Steps steps={turn.steps} />
                </details>
              </>
            )}
          </section>
        ))}
      </div>
      {offers && last.state === "done" && others.length > 0 && (
        <div className="ask-as">
          {next && (
            <button type="button" className={several ? undefined : "primary"} onClick={() => onAskAs(next, last)}>
              Ask as {next.name} ({role(next)}, {reach(next.groups, session.library)})
            </button>
          )}
          <details>
            <summary>{next ? "Someone else" : "Ask as someone else"}</summary>
            <ul>
              {others.map((person) => (
                <li key={person.id}>
                  <button type="button" className="person" onClick={() => onAskAs(person, last)}>
                    <span className="badge" aria-hidden="true">
                      {person.name[0]}
                    </span>
                    <span>
                      <b>{person.name}</b>
                      <small>
                        {person.title}, {reach(person.groups, session.library)}
                      </small>
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          </details>
        </div>
      )}
    </article>
  );
}
