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
  state: "running" | "done" | "failed";
  steps: LiveStep[];
  recorded: boolean;
  runId: string;
  answer: FinalAnswer | null;
  error: string;
  /** Before this moment the server says no again. 0 when it did not name one. */
  notBefore: number;
  /** The cited pages, read as this person. */
  pages: Record<string, HandbookPage>;
}

type Library = { name: string; pages: number }[];

export const unanswered = { steps: [], recorded: false, runId: "", answer: null, error: "", notBefore: 0, pages: {} };

const same = (a: Step, b: Step) => a.name === b.name && JSON.stringify(a.input) === JSON.stringify(b.input);

export function withStep(steps: LiveStep[], step: Step, running: boolean): LiveStep[] {
  if (running) return [...steps, { ...step, running }];
  const at = steps.findIndex((other) => other.running && same(other, step));
  if (at < 0) return [...steps, { ...step, running }];
  return steps.map((other, n) => (n === at ? { ...step, running } : other));
}

/** Bring the question to the top with this turn in it. The same person asked it in the same way before: then this one
    takes that place, so that two answers side by side don't trade sides. */
export function withTurn(turns: Turn[], turn: Turn): Turn[] {
  const again = (old: Turn) =>
    old.question === turn.question && old.person.id === turn.person.id && old.mode === turn.mode;
  const same = turns.filter((old) => old.question === turn.question);
  return [
    ...(same.some(again) ? same.map((old) => (again(old) ? turn : old)) : [turn, ...same]),
    ...turns.filter((old) => old.question !== turn.question),
  ];
}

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

/** Whom to ask next, because their answer can differ: someone who can open other quoted pages than everyone who was
    asked, or if nothing was found, whoever can open most of what is still closed. Nobody, when it would be a repeat. */
export function partner(turns: Turn[], people: Person[], library: Library): Person | undefined {
  const left = people
    .filter((person) => !turns.some((turn) => turn.person.id === person.id))
    .sort((a, b) => pagesFor(a, library) - pagesFor(b, library));
  const cited = turns.flatMap((turn) => Object.values(turn.pages));
  if (cited.length === 0) {
    const closed = library.filter((shelf) => !turns.some((turn) => turn.person.groups.includes(shelf.name)));
    return left.findLast((person) => closed.some((shelf) => person.groups.includes(shelf.name)));
  }
  const view = (person: Person) => cited.map((page) => opens(person, page.groups)).join();
  const seen = new Set(turns.map((turn) => view(turn.person)));
  return left.find((person) => !seen.has(view(person)));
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

/** Everyone's questions and answers, by the id of the person who had them on the screen. */
export type Desks = Record<string, Turn[]>;

// Kept for this tab only, so that a reload or a look at another screen doesn't lose an answer.
const KEPT = "desks";
const LEFT = "This page was loaded again before the answer was finished.";

export function keep(desks: Desks) {
  try {
    sessionStorage.setItem(KEPT, JSON.stringify(desks));
  } catch {
    try {
      sessionStorage.removeItem(KEPT); // full: better none than old ones
    } catch {
      /* blocked */
    }
  }
}

export function kept(): Desks {
  try {
    const desks = JSON.parse(sessionStorage.getItem(KEPT) ?? "{}") as Desks;
    const cut = (turn: Turn): Turn => (turn.state === "running" ? { ...turn, state: "failed", error: LEFT } : turn);
    return Object.fromEntries(Object.entries(desks).map(([user, turns]) => [user, turns.map(cut)]));
  } catch {
    return {};
  }
}
