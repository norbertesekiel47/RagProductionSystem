"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError, ask, pagePath } from "./api";
import type { FinalAnswer, HandbookPage, Mode, Person, Step } from "./types";

export interface LiveStep extends Step {
  running: boolean;
}

export interface Turn {
  key: number;
  question: string;
  mode: Mode;
  person: Person;
  state: "running" | "done" | "failed";
  steps: LiveStep[];
  recorded: boolean;
  runId: string;
  answer: FinalAnswer | null;
  error: string;
  /** The cited pages, read while this person was signed in. */
  pages: Record<string, HandbookPage>;
}

const same = (a: Step, b: Step) => a.name === b.name && JSON.stringify(a.input) === JSON.stringify(b.input);

export function withStep(steps: LiveStep[], step: Step, running: boolean): LiveStep[] {
  if (running) return [...steps, { ...step, running }];
  const at = steps.findIndex((other) => other.running && same(other, step));
  if (at < 0) return [...steps, { ...step, running }];
  return steps.map((other, n) => (n === at ? { ...step, running } : other));
}

async function citedPages(answer: FinalAnswer): Promise<Record<string, HandbookPage>> {
  const ids = [...new Set(answer.sentences.flatMap((s) => s.citations.map((c) => c.document_id)))];
  const pages = await Promise.all(
    ids.map((id) => api<HandbookPage>(`/documents/${pagePath(id)}`).catch(() => null)),
  );
  return Object.fromEntries(pages.filter((page) => page !== null).map((page) => [page.id, page]));
}

/** Questions and their answers, newest first. One question runs at a time. */
export function useAsk() {
  const [turns, setTurns] = useState<Turn[]>([]);
  const running = useRef<AbortController | null>(null);
  const next = useRef(1);

  const change = useCallback((key: number, update: (turn: Turn) => Partial<Turn>) => {
    setTurns((all) => all.map((turn) => (turn.key === key ? { ...turn, ...update(turn) } : turn)));
  }, []);

  const stop = useCallback(() => running.current?.abort(), []);

  const clear = useCallback(() => {
    running.current?.abort();
    setTurns([]);
  }, []);

  const start = useCallback(
    async (question: string, mode: Mode, person: Person) => {
      running.current?.abort();
      const control = new AbortController();
      running.current = control;
      const key = next.current++;
      setTurns((all) => [
        {
          key,
          question,
          mode,
          person,
          state: "running",
          steps: [],
          recorded: false,
          runId: "",
          answer: null,
          error: "",
          pages: {},
        },
        ...all,
      ]);
      try {
        for await (const event of ask(question, mode, control.signal)) {
          if (event.type === "run") change(key, () => ({ runId: event.data.id, recorded: event.data.recorded }));
          else if (event.type === "step") change(key, (turn) => ({ steps: withStep(turn.steps, event.data, true) }));
          else if (event.type === "step_done")
            change(key, (turn) => ({ steps: withStep(turn.steps, event.data, false) }));
          else if (event.type === "answer") {
            const answer = event.data;
            const pages = await citedPages(answer);
            control.signal.throwIfAborted(); // stopped, or left, while the pages were read
            change(key, () => ({ answer, pages, state: "done" }));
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
    },
    [change],
  );

  useEffect(() => () => running.current?.abort(), []);

  return { turns, start, stop, clear };
}
