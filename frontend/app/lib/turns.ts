import type { FinalAnswer, HandbookPage, Mode, Person, Step } from "./types";

export interface LiveStep extends Step {
  running: boolean;
}

/** One question asked as one person. */
export interface Turn {
  key: number;
  question: string;
  mode: Mode;
  person: Person;
  /** Waiting: it is asked as soon as the first of two people has an answer. */
  state: "waiting" | "running" | "done" | "failed";
  steps: LiveStep[];
  recorded: boolean;
  runId: string;
  answer: FinalAnswer | null;
  error: string;
  /** The cited pages, read while this person was signed in. */
  pages: Record<string, HandbookPage>;
}

type Library = { name: string; pages: number }[];

export const unanswered = { steps: [], recorded: false, runId: "", answer: null, error: "", pages: {} };

const same = (a: Step, b: Step) => a.name === b.name && JSON.stringify(a.input) === JSON.stringify(b.input);

export function withStep(steps: LiveStep[], step: Step, running: boolean): LiveStep[] {
  if (running) return [...steps, { ...step, running }];
  const at = steps.findIndex((other) => other.running && same(other, step));
  if (at < 0) return [...steps, { ...step, running }];
  return steps.map((other, n) => (n === at ? { ...step, running } : other));
}

/** Put a turn on top. The same question asked before in the same way by the same person makes room for it. */
export const withTurn = (turns: Turn[], turn: Turn): Turn[] => [
  turn,
  ...turns.filter(
    (old) => old.question !== turn.question || old.person.id !== turn.person.id || old.mode !== turn.mode,
  ),
];

/** One question with everyone's answer to it, in the order they were asked. The newest question comes first. */
export interface Exchange {
  question: string;
  turns: Turn[];
}

export function exchanges(turns: Turn[]): Exchange[] {
  const found = new Map<string, Turn[]>();
  for (const turn of turns) found.set(turn.question, [turn, ...(found.get(turn.question) ?? [])]);
  return [...found].map(([question, asked]) => ({ question, turns: asked }));
}

const opens = (person: Person, groups: string[]) => groups.some((group) => person.groups.includes(group));
const pagesFor = (person: Person, library: Library) =>
  library.reduce((sum, shelf) => sum + (person.groups.includes(shelf.name) ? shelf.pages : 0), 0);

/** Whom to ask next: someone who can't open a page this answer rests on, or if nothing was found, whoever can open most. */
export function partner(turns: Turn[], people: Person[], library: Library): Person | undefined {
  const asked = new Set(turns.map((turn) => turn.person.id));
  const left = people
    .filter((person) => !asked.has(person.id))
    .sort((a, b) => pagesFor(a, library) - pagesFor(b, library));
  const cited = turns.flatMap((turn) => Object.values(turn.pages));
  if (cited.length === 0) return left.at(-1);
  return left.find((person) => cited.some((page) => !opens(person, page.groups))) ?? left[0];
}

/** The quoted pages each person can't open. It is worked out here, from what the others were allowed to read. */
export function gaps(turns: Turn[]): { person: Person; toldNothing: boolean; pages: HandbookPage[] }[] {
  const cited = new Map(turns.flatMap((turn) => Object.values(turn.pages)).map((page) => [page.id, page]));
  return turns
    .filter((turn) => turn.state === "done")
    .map(({ person, answer }) => ({
      person,
      toldNothing: answer?.status === "not_found",
      pages: [...cited.values()].filter((page) => !opens(person, page.groups)),
    }));
}

// Kept for this tab only, so that a reload or a look at another screen doesn't lose an answer. It says whose they
// are, and nobody else gets them back.
const KEPT = "turns";
const LEFT = "This page was loaded again before the answer was finished.";

export function keep(user: string, turns: Turn[]) {
  try {
    sessionStorage.setItem(KEPT, JSON.stringify({ user, turns }));
  } catch {
    try {
      sessionStorage.removeItem(KEPT); // full: better none than old ones
    } catch {
      /* blocked */
    }
  }
}

export function kept(user: string): Turn[] {
  try {
    const found = JSON.parse(sessionStorage.getItem(KEPT) ?? "null") as { user: string; turns: Turn[] } | null;
    if (found?.user !== user) return [];
    return found.turns
      .filter((turn) => turn.state !== "waiting")
      .map((turn) => (turn.state === "running" ? { ...turn, state: "failed", error: LEFT } : turn));
  } catch {
    return [];
  }
}
