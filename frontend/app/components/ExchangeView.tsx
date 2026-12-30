"use client";

import { groupName, reach, withArticle } from "../lib/format";
import { gaps, partner, type Exchange, type Turn } from "../lib/turns";
import type { Citation, HandbookPage, Person, Session } from "../lib/types";
import { AnswerView } from "./AnswerView";
import { Reach } from "./Reach";
import { Steps, stepSummary } from "./Steps";

interface Props {
  exchange: Exchange;
  session: Session;
  /** The newest question offers to ask someone else, once nothing is running. */
  offers: boolean;
  /** Which quote of which turn is open in the reading pane. */
  open: { turn: number | null; key: string | null } | null;
  onOpen: (turn: Turn, citation: Citation) => void;
  onAskAs: (person: Person, turn: Turn) => void;
  /** Look into a run of someone who isn't signed in now. */
  onStepsAs: (turn: Turn) => void;
}

/** One question and everyone's answer to it, side by side where there is room. */
export function ExchangeView({ exchange, session, offers, open, onOpen, onAskAs, onStepsAs }: Props) {
  const { question, turns } = exchange;
  const several = turns.length > 1;
  const quoted = [
    ...new Map(turns.flatMap((turn) => Object.values(turn.pages)).map((page) => [page.id, page])).values(),
  ];
  const last = turns[turns.length - 1];
  const next = offers ? partner(turns, session.people, session.library) : undefined;
  const others = session.people.filter((person) => person.id !== last.person.id);

  return (
    <article className="exchange">
      <h2>{question}</h2>
      <div className={`answers${several ? " several" : ""}`}>
        {turns.map((turn) => (
          <section key={turn.key} className="turn" aria-label={`Asked as ${turn.person.name}`}>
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
            {turn.state === "waiting" && <p className="note">Next, when {turns[0].person.name} has an answer.</p>}
            {turn.state === "running" && <Steps steps={turn.steps} />}
            {turn.state === "failed" && (
              <div className="notice warn problem">
                <p>{turn.error}</p>
                <button type="button" onClick={() => onAskAs(turn.person, turn)}>
                  Ask again
                </button>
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
                  onSteps={turn.person.id === session.user?.id ? undefined : () => onStepsAs(turn)}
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
      {several && turns.every((turn) => turn.state === "done") && quoted.length > 0 && <Difference turns={turns} />}
      {offers && last.state === "done" && (
        <div className="ask-as">
          {next && (
            <button type="button" className={several ? undefined : "primary"} onClick={() => onAskAs(next, last)}>
              Ask as {next.name}, {withArticle(next.title.toLowerCase())} who can open{" "}
              {reach(next.groups, session.library)}
            </button>
          )}
          <details>
            <summary>Someone else</summary>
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

const and = new Intl.ListFormat("en", { type: "conjunction" });
const titles = (pages: HandbookPage[]) => and.format([...new Set(pages.map((page) => page.title))]);
const groupsOf = (pages: HandbookPage[]) => and.format([...new Set(pages.map((page) => groupName(page.groups[0])))]);

/** Why the answers differ, in words. The answers themselves never say it: only someone who saw both can know. */
function Difference({ turns }: { turns: Turn[] }) {
  const closed = gaps(turns).filter((gap) => gap.pages.length > 0);
  return (
    <div className="difference">
      <h3>What made the difference</h3>
      {closed.map(({ person, pages, toldNothing }) => (
        <p key={person.id}>
          {person.name} can&apos;t open <b>{titles(pages)}</b>, {pages.length === 1 ? "a page" : "pages"} for{" "}
          {groupsOf(pages)}. The database hid {pages.length === 1 ? "it" : "them"} from the agent too
          {toldNothing && `, so ${person.name} is told only that nothing was found`}.
        </p>
      ))}
      {closed.length === 0 && (
        <p>Not access. Everyone here can open every page that was quoted, so any difference is the agent&apos;s.</p>
      )}
    </div>
  );
}
