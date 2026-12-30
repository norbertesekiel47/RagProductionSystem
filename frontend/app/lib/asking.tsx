"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { api, ApiError, ask as send, pagePath } from "./api";
import { useSession } from "./session";
import { keep, kept, unanswered, withStep, withTurn, type Turn } from "./turns";
import type { FinalAnswer, HandbookPage, Mode, Person } from "./types";

interface Asking {
  /** Questions and their answers, newest first. One question runs at a time. */
  turns: Turn[];
  busy: boolean;
  /** Set when changing person failed. */
  problem: string;
  /** Ask as whoever is signed in. */
  ask: (question: string, mode: Mode) => Promise<void>;
  /** Sign in as this person and ask the same question. The answers so far stay, to be compared. */
  askAs: (person: Person, question: string, mode: Mode) => Promise<void>;
  /** Ask as whoever is signed in, and then as someone else. */
  askBoth: (question: string, other: Person, mode: Mode) => Promise<void>;
  /** Sign in as someone whose answer is on the screen, to look into it. The answers stay. */
  become: (person: Person) => Promise<boolean>;
  stop: () => void;
  clear: () => void;
}

const nothing = async () => {};
const AskingContext = createContext<Asking>({
  turns: [],
  busy: false,
  problem: "",
  ask: nothing,
  askAs: nothing,
  askBoth: nothing,
  become: async () => false,
  stop: () => {},
  clear: () => {},
});

export const useAsking = () => useContext(AskingContext);

async function citedPages(answer: FinalAnswer): Promise<Record<string, HandbookPage>> {
  const ids = [...new Set(answer.sentences.flatMap((s) => s.citations.map((c) => c.document_id)))];
  const pages = await Promise.all(ids.map((id) => api<HandbookPage>(`/documents/${pagePath(id)}`).catch(() => null)));
  return Object.fromEntries(pages.filter((page) => page !== null).map((page) => [page.id, page]));
}

/** Holds the answers above the screens, so that opening a run or a page and coming back finds them again. */
export function AskingProvider({ children }: { children: React.ReactNode }) {
  const { session, signIn } = useSession();
  const user = session?.user ?? null;
  const userId = user?.id;
  const [turns, setTurns] = useState<Turn[]>([]);
  const [problem, setProblem] = useState("");
  const running = useRef<AbortController | null>(null);
  const next = useRef(1);
  const shownFor = useRef<string | undefined>(undefined);
  const comparing = useRef(false);

  const change = useCallback((key: number, update: (turn: Turn) => Partial<Turn>) => {
    setTurns((all) => all.map((turn) => (turn.key === key ? { ...turn, ...update(turn) } : turn)));
  }, []);
  const stop = useCallback(() => running.current?.abort(), []);
  const clear = useCallback(() => {
    running.current?.abort();
    setTurns([]);
  }, []);

  // Changing person is a new sign-in, so the last person's answers go, and are never kept under the next one's
  // name. Asking the same question as someone else is the exception: seeing the two side by side is the point of it.
  useEffect(() => {
    if (!userId) return;
    if (shownFor.current === userId) return keep(userId, turns);
    const first = shownFor.current === undefined;
    shownFor.current = userId;
    if (first) {
      const before = kept(userId);
      next.current = Math.max(0, ...before.map((turn) => turn.key)) + 1;
      setTurns(before);
    } else if (comparing.current) {
      comparing.current = false;
      keep(userId, turns);
    } else clear();
  }, [userId, turns, clear]);

  const add = useCallback((question: string, mode: Mode, person: Person, state: Turn["state"]) => {
    const key = next.current++;
    setTurns((all) => withTurn(all, { key, question, mode, person, state, ...unanswered }));
    return key;
  }, []);

  /** Runs one turn to its end. True when it got an answer. */
  const run = useCallback(
    async (key: number, question: string, mode: Mode): Promise<boolean> => {
      running.current?.abort();
      const control = new AbortController();
      running.current = control;
      let answered = false;
      try {
        for await (const event of send(question, mode, control.signal)) {
          if (event.type === "run") change(key, () => ({ runId: event.data.id, recorded: event.data.recorded }));
          else if (event.type === "step") change(key, (turn) => ({ steps: withStep(turn.steps, event.data, true) }));
          else if (event.type === "step_done")
            change(key, (turn) => ({ steps: withStep(turn.steps, event.data, false) }));
          else if (event.type === "answer") {
            const answer = event.data;
            const pages = await citedPages(answer);
            control.signal.throwIfAborted(); // stopped, or left, while the pages were read
            change(key, () => ({ answer, pages, state: "done" }));
            answered = true;
          } else if (event.type === "error") {
            const { message } = event.data;
            change(key, () => ({ error: message, state: "failed" }));
          }
        }
        change(key, (turn) =>
          turn.state === "running" ? { error: "The connection closed early. Please try again.", state: "failed" } : {},
        );
      } catch (error) {
        const message = control.signal.aborted
          ? "You stopped this one."
          : error instanceof ApiError
            ? error.message
            : "The connection dropped. Please try again.";
        change(key, () => ({ error: message, state: "failed" }));
      } finally {
        if (running.current === control) running.current = null;
      }
      return answered && !control.signal.aborted;
    },
    [change],
  );

  /** Sign in as another person of the comparison. The answers on the screen stay. */
  const become = useCallback(
    async (person: Person): Promise<boolean> => {
      setProblem("");
      if (person.id === shownFor.current) return true;
      comparing.current = true;
      try {
        await signIn(person.id);
        return true;
      } catch {
        comparing.current = false;
        setProblem(`Could not switch to ${person.name}. Please try again.`);
        return false;
      }
    },
    [signIn],
  );

  const ask = useCallback(
    async (question: string, mode: Mode) => {
      if (!user) return;
      setProblem("");
      stop();
      await run(add(question, mode, user, "running"), question, mode);
    },
    [user, stop, add, run],
  );

  const askAs = useCallback(
    async (person: Person, question: string, mode: Mode) => {
      stop();
      if (await become(person)) await run(add(question, mode, person, "running"), question, mode);
    },
    [stop, become, add, run],
  );

  const askBoth = useCallback(
    async (question: string, other: Person, mode: Mode) => {
      if (!user) return;
      stop();
      const first = add(question, mode, user, "running");
      const second = add(question, mode, other, "waiting");
      if ((await run(first, question, mode)) && (await become(other))) {
        change(second, () => ({ state: "running" }));
        await run(second, question, mode);
      } else setTurns((all) => all.filter((turn) => turn.key !== second));
    },
    [user, stop, add, run, become, change],
  );

  const busy = turns.some((turn) => turn.state === "running" || turn.state === "waiting");
  const value = useMemo(
    () => ({ turns, busy, problem, ask, askAs, askBoth, become, stop, clear }),
    [turns, busy, problem, ask, askAs, askBoth, become, stop, clear],
  );
  return <AskingContext.Provider value={value}>{children}</AskingContext.Provider>;
}
