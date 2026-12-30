"use client";

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { quoteKey } from "./components/AnswerView";
import { Contrast } from "./components/Contrast";
import { ExchangeView } from "./components/ExchangeView";
import { CloseIcon } from "./components/icons";
import { Library } from "./components/Library";
import { Reader } from "./components/Reader";
import { api, pagePath } from "./lib/api";
import { useAsking } from "./lib/asking";
import { day, groupName } from "./lib/format";
import { openFromShelf, returnToShelf } from "./lib/pageMorph";
import { useSession } from "./lib/session";
import { exchanges, type Turn } from "./lib/turns";
import type { Citation, HandbookPage, Mode, PageSummary, Person } from "./lib/types";

/** What the reading pane shows: a page, and which quote brought us there. */
interface Opened {
  /** Who was signed in when it opened. It closes when that changes. */
  user: string | undefined;
  page: HandbookPage;
  quotes: Citation[];
  key: string | null;
  turn: number | null;
  /** Someone chose it, so the keyboard follows. A page that opens by itself leaves the keyboard where it is. */
  chosen: boolean;
}

interface Offer {
  user?: string;
  questions: string[];
  contrast: { question: string; other: string } | null;
}

const NOBODY = new Set<string>();
const NO_OFFER: Offer = { questions: [], contrast: null };
/** How long the quoted page stays lit on the shelf before it opens. */
const SHELF_MS = 900;
const MOST = 500;
/** On a small screen a page opens as a sheet over the answers. */
const small = () => window.matchMedia?.("(max-width: 1100px)").matches ?? false;
const wide = () => window.matchMedia?.("(min-width: 1101px)").matches ?? false;

export default function AskPage() {
  const { session, refresh } = useSession();
  const { turns, busy, problem, ask, askAs, askBoth, become, stop, clear } = useAsking();
  const router = useRouter();
  const [draft, setDraft] = useState("");
  const [mode, setMode] = useState<Mode>("agent");
  const [pane, setOpened] = useState<Opened | null>(null);
  const [unopened, setUnopened] = useState<{ user?: string; title: string } | null>(null);
  const [found, setOffer] = useState<Offer>(NO_OFFER);
  const shownFor = useRef(0);
  const opening = useRef(0);
  const inHistory = useRef(false);
  const cameFrom = useRef<HTMLElement | null>(null);
  const pageTitle = useRef<HTMLHeadingElement>(null);
  const turnsList = useRef<HTMLDivElement>(null);
  const user = session?.user ?? null;
  const userId = user?.id;
  // Nothing that was read or suggested for the last person is shown to the next one.
  const opened = pane?.user === userId ? pane : null;
  const offer = found.user === userId ? found : NO_OFFER;
  const shelfProblem = unopened?.user === userId ? unopened?.title : undefined;
  const latest = turns[0];
  const asked = useMemo(() => exchanges(turns), [turns]);
  const newest = asked[0];
  const comparing = (newest?.turns.length ?? 0) > 1;

  const show = useCallback((next: Opened) => {
    window.clearTimeout(opening.current);
    setUnopened(null);
    if (next.chosen) {
      const active = document.activeElement;
      // Moving from quote to quote keeps the first place to go back to.
      if (active instanceof HTMLElement && !active.closest(".desk.has-page")) cameFrom.current = active;
      // On a phone, Back closes the sheet and stays on this screen.
      if (small() && !inHistory.current) {
        window.history.pushState(null, "");
        inHistory.current = true;
      }
    }
    openFromShelf(next.page.id, () => setOpened(next));
  }, []);
  const openQuote = useCallback(
    (turn: Turn, citation: Citation, chosen = true) => {
      const page = turn.pages[citation.document_id];
      if (page) show({ user: userId, page, quotes: [citation], key: quoteKey(citation), turn: turn.key, chosen });
    },
    [show, userId],
  );

  /** Put the page away at once. */
  const putAway = useCallback(() => {
    window.clearTimeout(opening.current);
    setOpened(null);
    if (inHistory.current) {
      inHistory.current = false;
      window.history.back();
    }
  }, []);
  const close = useCallback(() => {
    if (!opened) return;
    returnToShelf(opened.page.id, putAway);
    const back = cameFrom.current;
    cameFrom.current = null;
    // The shelf is drawn again when a page closes, so a sheet on it has to be looked up.
    const place = back?.dataset.page ? `.library [data-page="${CSS.escape(back.dataset.page)}"]` : "";
    window.requestAnimationFrame(() => (place ? document.querySelector<HTMLElement>(place) : back)?.focus());
  }, [opened, putAway]);

  useEffect(() => {
    const onBack = () => {
      inHistory.current = false;
      setOpened(null);
    };
    window.addEventListener("popstate", onBack);
    return () => window.removeEventListener("popstate", onBack);
  }, []);
  useEffect(() => {
    if (!opened) return;
    const onKey = (event: KeyboardEvent) => event.key === "Escape" && close();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [opened, close]);
  useEffect(() => {
    if (opened?.chosen) pageTitle.current?.focus({ preventScroll: true });
  }, [opened]);

  // Another person, another set of questions.
  const signedIn = useRef(userId);
  useEffect(() => {
    let left = false;
    signedIn.current = userId;
    window.clearTimeout(opening.current);
    if (userId)
      api<Offer>("/suggested").then(
        (questions) => !left && setOffer({ ...questions, user: userId }),
        () => undefined,
      );
    return () => {
      left = true;
    };
  }, [userId]);

  // On a small screen the title and the question box fill the view, so bring the new question to the top.
  const latestKey = busy ? latest?.key : undefined;
  useEffect(() => {
    if (latestKey && small()) turnsList.current?.scrollIntoView({ block: "start" });
  }, [latestKey]);

  // When an answer arrives on a wide screen, open its first quote. Two answers side by side need the room themselves.
  useEffect(() => {
    if (!latest || busy || shownFor.current === latest.key) return;
    shownFor.current = latest.key;
    void refresh();
    const first = latest.answer?.sentences.flatMap((sentence) => sentence.citations)[0];
    if (!first || comparing || !wide()) return;
    // First the page lights up on its shelf, then it opens. Whatever the reader does in between wins.
    opening.current = window.setTimeout(() => openQuote(latest, first, false), SHELF_MS);
  }, [latest, busy, comparing, refresh, openQuote]);
  useEffect(() => () => window.clearTimeout(opening.current), []);

  async function openPage(summary: PageSummary) {
    const page = await api<HandbookPage>(`/documents/${pagePath(summary.id)}`).catch(() => null);
    // A page read for one person is not opened for the next.
    if (signedIn.current !== userId) return;
    if (page) show({ user: userId, page, quotes: [], key: null, turn: null, chosen: true });
    else setUnopened({ user: userId, title: summary.title });
  }

  function submit(question: string, other?: Person) {
    const text = question.trim();
    if (!user || text.length < 3) return;
    putAway();
    setDraft("");
    void (other ? askBoth(text, other, "agent") : ask(text, mode));
  }

  const { read, cited } = useMemo(() => {
    if (!latest || latest.person.id !== userId) return { read: NOBODY, cited: NOBODY };
    return {
      read: new Set(latest.steps.flatMap((step) => step.hits.map((hit) => hit.document_id))),
      cited: new Set(latest.answer?.sentences.flatMap((s) => s.citations.map((c) => c.document_id)) ?? []),
    };
  }, [latest, userId]);

  const other = session?.people.find((person) => person.id === offer.contrast?.other);
  const first = turns.length === 0;
  // Side by side, the page covers the answer that it does not belong to.
  const openedTurn = comparing && opened ? (newest?.turns.findIndex((turn) => turn.key === opened.turn) ?? 0) : 0;

  return (
    <div className={`ask${comparing ? " comparing" : ""}`}>
      <div className="ask-main">
        <header className="ask-head">
          <h1>Ask the handbook</h1>
          {first && (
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
            maxLength={MOST}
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
              <span>Answer with</span>
              <select value={mode} onChange={(event) => setMode(event.target.value as Mode)}>
                <option value="agent">the agent</option>
                <option value="plain">one search</option>
              </select>
            </label>
            {draft.length > MOST - 100 && (
              <span className="note">
                {draft.length} of {MOST}
              </span>
            )}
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

        {first && user && session && other && offer.contrast && (
          <Contrast
            question={offer.contrast.question}
            people={[user, other]}
            library={session.library}
            onAsk={() => offer.contrast && submit(offer.contrast.question, other)}
          />
        )}
        {first && offer.questions.length > 0 && (
          <section className="suggestions" aria-label="Questions to try">
            <h2>{other ? `Or ask as ${user?.name} alone` : "Try one of these"}</h2>
            <ul>
              {offer.questions
                .filter((question) => question !== offer.contrast?.question)
                .map((question) => (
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
          {session &&
            asked.map((exchange, n) => (
              <ExchangeView
                key={exchange.question}
                exchange={exchange}
                session={session}
                offers={n === 0 && !busy}
                open={opened}
                onOpen={openQuote}
                onAskAs={(person, turn) => {
                  putAway();
                  void askAs(person, turn.question, turn.mode);
                }}
                onStepsAs={(turn) =>
                  void become(turn.person).then((done) => done && router.push(`/runs/${turn.runId}`))
                }
              />
            ))}
        </div>
        {!first && !busy && (
          <button type="button" className="plain clear" onClick={() => (putAway(), clear())}>
            Clear these answers
          </button>
        )}
      </div>

      {opened ? (
        <aside
          className={`desk has-page${openedTurn % 2 === 1 ? " over-first" : ""}`}
          aria-label="Source page"
          {...(small() && { role: "dialog", "aria-modal": true })}
        >
          <div className="desk-bar">
            <div>
              <h2 ref={pageTitle} tabIndex={-1}>
                {opened.page.title}
              </h2>
              <p className="note">
                {opened.page.groups.map(groupName).join(", ")}, in force from {day(opened.page.effective_from)}
              </p>
            </div>
            <button type="button" className="icon-button desk-close" aria-label="Close the page" onClick={close}>
              <CloseIcon />
            </button>
          </div>
          <Reader page={opened.page} quotes={opened.quotes} />
        </aside>
      ) : (
        !comparing && (
          <aside className="desk" aria-label="Library">
            {shelfProblem && (
              <p className="notice bad" role="alert">
                “{shelfProblem}” could not be opened. Please try again.
              </p>
            )}
            <Library read={read} cited={cited} onOpen={(page) => void openPage(page)} />
          </aside>
        )
      )}
    </div>
  );
}
