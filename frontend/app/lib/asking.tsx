"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { api, ApiError, ask as send, pagePath } from "./api";
import { useSession } from "./session";
import { keep, kept, unanswered, withStep, withTurn, type Desks, type Turn } from "./turns";
import type { FinalAnswer, HandbookPage, Mode, Person } from "./types";

interface Asking {
  /** The questions of whoever is signed in, with their answers, newest first. */
  turns: Turn[];
  busy: boolean;
  /** Ask as each of these people, all at the same moment. Who is signed in stays the same. */
  ask: (question: string, mode: Mode, people: Person[]) => void;
  stop: () => void;
  clear: () => void;
}

const nothing = () => {};
const AskingContext = createContext<Asking>({ turns: [], busy: false, ask: nothing, stop: nothing, clear: nothing });

export const useAsking = () => useContext(AskingContext);

async function citedPages(answer: FinalAnswer, as: string): Promise<Record<string, HandbookPage>> {
  const ids = [...new Set(answer.sentences.flatMap((s) => s.citations.map((c) => c.document_id)))];
  const read = (id: string) => api<HandbookPage>(`/documents/${pagePath(id)}`, { as }).catch(() => null);
  const pages = await Promise.all(ids.map(read));
  return Object.fromEntries(pages.filter((page) => page !== null).map((page) => [page.id, page]));
}

const STOPPED = "You stopped this one.";
const REPLACED = "This one was stopped when you asked the next question.";

/** Runs one turn to its end, and tells `change` about everything that happens to it. */
async function run(turn: Turn, signal: AbortSignal, change: (update: (turn: Turn) => Partial<Turn>) => void) {
  const fail = (error: string, notBefore = 0) => change(() => ({ error, notBefore, state: "failed" }));
  try {
    for await (const event of send(turn.question, turn.mode, signal, turn.person.id)) {
      if (event.type === "run") change(() => ({ runId: event.data.id, recorded: event.data.recorded }));
      else if (event.type === "step") change(({ steps }) => ({ steps: withStep(steps, event.data, true) }));
      else if (event.type === "step_done") change(({ steps }) => ({ steps: withStep(steps, event.data, false) }));
      else if (event.type === "answer") {
        const pages = await citedPages(event.data, turn.person.id);
        signal.throwIfAborted(); // stopped, or left, while the pages were read
        change(() => ({ answer: event.data, pages, state: "done" }));
      } else if (event.type === "error") fail(event.data.message);
    }
    change(({ state }) =>
      state === "running" ? { error: "The connection closed early. Please try again.", state: "failed" } : {},
    );
  } catch (error) {
    if (signal.aborted) fail(String(signal.reason));
    else if (error instanceof ApiError) fail(error.message, error.wait && Date.now() + error.wait * 1000);
    else fail("The connection dropped. Please try again.");
  }
}

/** Holds the answers above the screens, so that opening a run or a page and coming back finds them again. */
export function AskingProvider({ children }: { children: React.ReactNode }) {
  const { session } = useSession();
  const user = session?.user?.id;
  // Everyone has their own desk. Nobody finds another person's answers on it, and it is still there when they are back.
  const [desks, setDesks] = useState<Desks>(kept);
  const running = useRef(new Map<AbortController, Turn>());
  const next = useRef(0);
  const turns = useMemo(() => (user && desks[user]) || [], [user, desks]);

  /** Stops what is running, except the turns that `goesOn` names, and says why on each. */
  const halt = useCallback((why: string, goesOn?: (turn: Turn) => boolean) => {
    for (const [control, turn] of running.current) {
      if (goesOn?.(turn)) continue;
      control.abort(why);
      running.current.delete(control);
    }
  }, []);
  const stop = useCallback(() => halt(STOPPED), [halt]);
  // A new person starts afresh, so nothing goes on for the last one.
  useEffect(() => stop, [user, stop]);
  useEffect(() => keep(desks), [desks]);

  const ask = useCallback(
    (question: string, mode: Mode, people: Person[]) => {
      if (!user) return;
      // One question at a time. When one of two people is asked again, the other may finish.
      halt(REPLACED, (turn) => turn.question === question && !people.some((person) => person.id === turn.person.id));
      next.current ||= Date.now(); // so that no key repeats one that was kept over a reload
      const asked = people.map((person): Turn => ({
        key: next.current++,
        question,
        mode,
        person,
        state: "running",
        ...unanswered,
      }));
      setDesks((all) => ({ ...all, [user]: asked.reduce(withTurn, all[user] ?? []) }));
      for (const turn of asked) {
        const control = new AbortController();
        running.current.set(control, turn);
        void run(turn, control.signal, (update) =>
          setDesks((all) => ({
            ...all,
            [user]: (all[user] ?? []).map((old) => (old.key === turn.key ? { ...old, ...update(old) } : old)),
          })),
        ).finally(() => running.current.delete(control));
      }
    },
    [user, halt],
  );
  const clear = useCallback(() => {
    stop();
    if (user) setDesks((all) => ({ ...all, [user]: [] }));
  }, [user, stop]);

  const busy = turns.some((turn) => turn.state === "running");
  const value = useMemo(() => ({ turns, busy, ask, stop, clear }), [turns, busy, ask, stop, clear]);
  return <AskingContext.Provider value={value}>{children}</AskingContext.Provider>;
}
