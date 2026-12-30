"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AnswerView, quoteKey } from "./components/AnswerView";
import { CloseIcon } from "./components/icons";
import { Library } from "./components/Library";
import { Reader } from "./components/Reader";
import { Steps, stepSummary } from "./components/Steps";
import { api, pagePath } from "./lib/api";
import { reach } from "./lib/format";
import { openFromShelf, returnToShelf } from "./lib/pageMorph";
import { useSession } from "./lib/session";
import type { Citation, HandbookPage, Mode, PageSummary, Person } from "./lib/types";
import { useAsk, type Turn } from "./lib/useAsk";

/** What the reading pane shows: a page, and which quote brought us there. */
interface Opened {
  page: HandbookPage;
  quotes: Citation[];
  key: string | null;
  turn: number | null;
}

const NOBODY = new Set<string>();
/** How long the quoted page stays lit on the shelf before it opens. */
const SHELF_MS = 900;

export default function AskPage() {
  const { session, problem, signIn, refresh } = useSession();
  const { turns, start, stop, clear } = useAsk();
  const [draft, setDraft] = useState("");
  const [mode, setMode] = useState<Mode>("agent");
  const [opened, setOpened] = useState<Opened | null>(null);
  const [suggestions, setSuggestions] = useState<string[]>([]);
  const comparing = useRef(false);
  const shownFor = useRef(0);
  const opening = useRef(0);
  const turnsList = useRef<HTMLDivElement>(null);
  const user = session?.user ?? null;
  const latest = turns[0];
  const busy = latest?.state === "running";

  const show = useCallback((next: Opened) => {
    window.clearTimeout(opening.current);
    openFromShelf(next.page.id, () => setOpened(next));
  }, []);
  const openQuote = useCallback(
    (turn: Turn, citation: Citation) => {
      const page = turn.pages[citation.document_id];
      if (page) show({ page, quotes: [citation], key: quoteKey(citation), turn: turn.key });
    },
    [show],
  );

  // Changing person is a new sign-in, so the last person's answers go. Asking the same question as someone
  // else is the exception: seeing the two side by side is the point of it.
  const userId = user?.id;
  const signedIn = useRef(userId);
  useEffect(() => {
    let left = false;
    signedIn.current = userId;
    window.clearTimeout(opening.current);
    if (comparing.current) comparing.current = false;
    else {
      clear();
      setOpened(null);
    }
    if (userId)
      api<{ questions: string[] }>("/suggested").then((r) => !left && setSuggestions(r.questions), () => undefined);
    return () => {
      left = true;
    };
  }, [userId, clear]);

  // On a small screen the title and the question box fill the view, so bring the new question to the top.
  const latestKey = latest?.key;
  useEffect(() => {
    if (latestKey && window.matchMedia?.("(max-width: 1100px)").matches) turnsList.current?.scrollIntoView({ block: "start" });
  }, [latestKey]);

  // When an answer arrives on a wide screen, open its first quote.
  useEffect(() => {
    if (!latest || latest.state === "running" || shownFor.current === latest.key) return;
    shownFor.current = latest.key;
    void refresh();
    const first = latest.answer?.sentences.flatMap((sentence) => sentence.citations)[0];
    if (!first || !window.matchMedia?.("(min-width: 1101px)").matches) return;
    // First the page lights up on its shelf, then it opens. Whatever the reader does in between wins.
    opening.current = window.setTimeout(() => openQuote(latest, first), SHELF_MS);
  }, [latest, refresh, openQuote]);
  useEffect(() => () => window.clearTimeout(opening.current), []);

  function close() {
    window.clearTimeout(opening.current);
    if (opened) returnToShelf(opened.page.id, () => setOpened(null));
  }

  async function openPage(summary: PageSummary) {
    const page = await api<HandbookPage>(`/documents/${pagePath(summary.id)}`).catch(() => null);
    // A page read for one person is not opened for the next.
    if (page && signedIn.current === userId) show({ page, quotes: [], key: null, turn: null });
  }

  function submit(question: string) {
    const text = question.trim();
    if (!user || text.length < 3) return;
    window.clearTimeout(opening.current);
    setDraft("");
    setOpened(null);
    void start(text, mode, user);
  }

  async function askAs(person: Person, turn: Turn) {
    window.clearTimeout(opening.current);
    comparing.current = person.id !== user?.id;
    await signIn(person.id);
    setOpened(null);
    void start(turn.question, turn.mode, person);
  }

  const { read, cited } = useMemo(() => {
    if (!latest || latest.person.id !== userId) return { read: NOBODY, cited: NOBODY };
    return {
      read: new Set(latest.steps.flatMap((step) => step.hits.map((hit) => hit.document_id))),
      cited: new Set(latest.answer?.sentences.flatMap((s) => s.citations.map((c) => c.document_id)) ?? []),
    };
  }, [latest, userId]);

  return (
    <div className="ask">
      <div className="ask-main">
        <header className="ask-head">
          <h1>Ask the handbook</h1>
          {turns.length === 0 && (
            <p>
              Every answer points to the exact words it rests on. People get answers only from pages they can open, so
              the same question can have two answers.
            </p>
          )}
        </header>
        <form
          className="composer"
          onSubmit={(event) => {
            event.preventDefault();
            submit(draft);
          }}
        >
          <label className="sr-only" htmlFor="question">
            Your question
          </label>
          <textarea
            id="question"
            rows={2}
            maxLength={500}
            value={draft}
            placeholder={user ? `What does ${user.name} want to know?` : "Your question"}
            onChange={(event) => setDraft(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
                event.preventDefault();
                submit(draft);
              }
            }}
          />
          <div className="composer-foot">
            <label className="mode">
              <span className="sr-only">How to answer</span>
              <select value={mode} onChange={(event) => setMode(event.target.value as Mode)}>
                <option value="agent">Agent</option>
                <option value="plain">Plain</option>
              </select>
            </label>
            {busy ? (
              // It takes the place of Ask, so the second click of a double click lands here.
              <button type="button" onClick={(event) => event.detail < 2 && stop()}>
                Stop
              </button>
            ) : (
              <button type="submit" className="primary" disabled={!user || draft.trim().length < 3}>
                Ask
              </button>
            )}
          </div>
        </form>

        {problem && (
          <p className="notice bad" role="alert">
            {problem}
          </p>
        )}
        {session && !session.live && (
          <p className="notice">
            No API key is set. The questions below replay answers recorded earlier, and anything else runs a keyword
            search.
          </p>
        )}

        {session?.public && (
          <p className="note">
            This is a shared demo. Other visitors can see what you ask, so don&apos;t type anything private.
          </p>
        )}

        {turns.length === 0 && suggestions.length > 0 && (
          <section className="suggestions" aria-label="Questions to try">
            <h2>Try one of these</h2>
            <ul>
              {suggestions.map((question) => (
                <li key={question}>
                  <button type="button" onClick={() => submit(question)}>
                    {question}
                  </button>
                </li>
              ))}
            </ul>
          </section>
        )}

        <div className="turns" aria-live="polite" ref={turnsList}>
          {turns.map((turn, n) => (
            <TurnView
              key={turn.key}
              turn={turn}
              reach={reach(turn.person.groups, session?.library ?? [])}
              repeated={turns[n - 1]?.question === turn.question}
              others={n === 0 ? (session?.people ?? []).filter((person) => person.id !== turn.person.id) : []}
              open={opened?.turn === turn.key ? opened.key : null}
              onOpen={(citation) => openQuote(turn, citation)}
              onAskAs={(person) => void askAs(person, turn)}
            />
          ))}
        </div>
      </div>

      <aside className={`desk${opened ? " has-page" : ""}`} aria-label={opened ? "Source page" : "Library"}>
        {opened ? (
          <>
            <button type="button" className="desk-close" onClick={close}>
              <CloseIcon />
              Close the page
            </button>
            <Reader page={opened.page} quotes={opened.quotes} />
          </>
        ) : (
          <Library read={read} cited={cited} onOpen={(page) => void openPage(page)} />
        )}
      </aside>
    </div>
  );
}

interface TurnProps {
  turn: Turn;
  /** How many pages this person can open, in words. */
  reach: string;
  /** The turn above asked the same thing as someone else, so the question is not repeated. */
  repeated: boolean;
  others: Person[];
  open: string | null;
  onOpen: (citation: Citation) => void;
  onAskAs: (person: Person) => void;
}

function TurnView({ turn, reach, repeated, others, open, onOpen, onAskAs }: TurnProps) {
  return (
    <article className={`turn${repeated ? " repeated" : ""}`}>
      {!repeated && <h2>{turn.question}</h2>}
      <p className="asker">
        <span className="badge on" aria-hidden="true">
          {turn.person.name[0]}
        </span>
        <span>
          {turn.person.name}, {turn.person.title.toLowerCase()}. Can open {reach}.
        </span>
      </p>
      {turn.state === "running" && <Steps steps={turn.steps} />}
      {turn.state === "failed" && <p className="notice warn">{turn.error}</p>}
      {turn.answer && (
        <>
          <AnswerView
            answer={turn.answer}
            totals={turn.answer.totals}
            runId={turn.runId}
            recorded={turn.recorded}
            open={open}
            onOpen={onOpen}
          />
          <details className="trail" open={turn.answer.status === "search_only"}>
            <summary>How it got there: {stepSummary(turn.steps)}</summary>
            <Steps steps={turn.steps} />
          </details>
          {others.length > 0 && (
            <div className="ask-as">
              <span>Switch person and ask the same</span>
              {others.map((person) => (
                <button key={person.id} type="button" title={person.title} onClick={() => onAskAs(person)}>
                  {person.name}
                </button>
              ))}
            </div>
          )}
        </>
      )}
    </article>
  );
}
