"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { quoteKey } from "./components/AnswerView";
import { Composer } from "./components/Composer";
import { Contrast, ContrastLoading } from "./components/Contrast";
import { ExchangeView } from "./components/ExchangeView";
import { Library } from "./components/Library";
import { Pane } from "./components/Pane";
import { api, pagePath } from "./lib/api";
import { useAsking } from "./lib/asking";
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
  turn: Turn | null;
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
/** On a small screen a page opens as a sheet over the answers. */
const small = () => window.matchMedia?.("(max-width: 1100px)").matches ?? false;
const wide = () => window.matchMedia?.("(min-width: 1101px)").matches ?? false;

export default function AskPage() {
  const { session, refresh } = useSession();
  const { turns, busy, ask, stop, clear } = useAsking();
  const [mode, setMode] = useState<Mode>("agent");
  const [pane, setOpened] = useState<Opened | null>(null);
  const [unopened, setUnopened] = useState<{ user?: string; title: string } | null>(null);
  const [found, setOffer] = useState<Offer>(NO_OFFER);
  const shownFor = useRef(0);
  const opening = useRef(0);
  const inHistory = useRef(false);
  const cameFrom = useRef<HTMLElement | null>(null);
  /** Set when a page closes: where the keyboard goes back to once the screen is drawn without it. */
  const goBackTo = useRef<HTMLElement | null>(null);
  const pageTitle = useRef<HTMLHeadingElement>(null);
  const turnsList = useRef<HTMLDivElement>(null);
  const user = session?.user ?? null;
  const userId = user?.id;
  // Nothing that was read or suggested for the last person is shown to the next one.
  const opened = pane?.user === userId ? pane : null;
  const offer = found.user === userId ? found : NO_OFFER;
  const shelfProblem = unopened?.user === userId ? unopened?.title : undefined;
  const asked = useMemo(() => exchanges(turns), [turns]);
  const newest = asked[0];
  /** The one that was asked last. */
  const latest = newest?.turns.reduce((last, turn) => (turn.key > last.key ? turn : last));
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
      if (page) show({ user: userId, page, quotes: [citation], key: quoteKey(citation), turn, chosen });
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
    goBackTo.current = cameFrom.current;
    returnToShelf(opened.page.id, putAway);
  }, [opened, putAway]);

  useEffect(() => {
    const onBack = () => {
      inHistory.current = false;
      goBackTo.current = cameFrom.current;
      setOpened(null);
    };
    window.addEventListener("popstate", onBack);
    return () => window.removeEventListener("popstate", onBack);
  }, []);
  useEffect(() => {
    if (opened) return;
    const back = goBackTo.current;
    goBackTo.current = null;
    cameFrom.current = null;
    // The shelf is drawn again when a page closes, so a sheet on it has to be looked up.
    const place = back?.dataset.page ? `.library [data-page="${CSS.escape(back.dataset.page)}"]` : "";
    (place ? document.querySelector<HTMLElement>(place) : back)?.focus();
  }, [opened]);
  useEffect(() => {
    // The page covers a small screen, so what is behind it stays still.
    if (!opened || !small()) return;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = "";
    };
  }, [opened]);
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
        () => !left && setOffer({ ...NO_OFFER, user: userId }),
      );
    return () => {
      left = true;
    };
  }, [userId]);

  // On a small screen the title and the question box fill the view, so bring the new question to the top.
  const running = busy ? newest?.question : undefined;
  useEffect(() => {
    if (running && small()) turnsList.current?.scrollIntoView({ block: "start" });
  }, [running]);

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

  function submit(question: string, people: Person[], how = mode) {
    cameFrom.current = null;
    putAway();
    ask(question, how, people);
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
  const place = comparing && opened ? newest.turns.findIndex((turn) => turn.key === opened.turn?.key) : 0;
  const owner = opened?.turn?.person;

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
        {first && (!userId || found.user !== userId) && <ContrastLoading />}
        {first && user && session && other && offer.contrast && (
          <Contrast
            question={offer.contrast.question}
            people={[user, other]}
            library={session.library}
            onAsk={() => offer.contrast && submit(offer.contrast.question, [user, other], "agent")}
          />
        )}
        <Composer
          user={user}
          mode={mode}
          onMode={setMode}
          busy={busy}
          onAsk={(question) => user && submit(question, [user])}
          onStop={stop}
        />

        {session && !session.live && (
          <p className="notice">
            No API key is set. The questions offered here replay answers recorded earlier, and anything else runs a
            keyword search.
          </p>
        )}
        {session?.public && (
          <p className="note">
            This is a shared demo. Other visitors can see what you ask, so don&apos;t type anything private.
          </p>
        )}

        {first && offer.questions.length > 0 && (
          <section className="suggestions" aria-label="Questions to try">
            <h2>{other ? `Or ask as ${user?.name} alone` : "Try one of these"}</h2>
            <ul>
              {offer.questions
                .filter((question) => question !== offer.contrast?.question)
                .map((question) => (
                  <li key={question}>
                    <button type="button" onClick={() => user && submit(question, [user])}>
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
                open={opened && { turn: opened.turn?.key ?? null, key: opened.key }}
                onOpen={openQuote}
                onAskAs={(person, turn) => submit(turn.question, [person], turn.mode)}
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
        <Pane
          page={opened.page}
          quotes={opened.quotes}
          as={owner && owner.id !== userId ? owner : undefined}
          sheet={small()}
          overFirst={place % 2 === 1}
          title={pageTitle}
          onClose={close}
        />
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
