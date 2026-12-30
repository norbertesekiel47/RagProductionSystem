// The files the evaluation commands write. See backend/app/evals/{report,ablation,calibrate,redteam}.py.

export interface Share {
  value: number;
  low: number;
  high: number;
}

export interface SystemResult {
  id: string;
  name: string;
  detail: string;
  model: string;
  runs: number;
  questions: number;
  right: Share;
  right_per_run: number[];
  made_up: Share;
  wrongly_refused: Share;
  rightly_refused: Share;
  found_evidence: Share;
  restricted_answered: { count: number; of: number };
  verified: { count: number; right: number; missed: number; of: number };
  /** How many answers the times come from. The first version was timed apart, on fewer. */
  timed: number;
  seconds_p50: number;
  seconds_p95: number | null;
  cost_usd: number;
  errors: number;
  by_category: Record<string, number>;
}

export interface RetrievalRow {
  name: string;
  detail: string;
  questions: number;
  recall: number;
  recall_low: number;
  recall_high: number;
  recall_at_10: number;
  mrr: number;
  names: number;
  name_recall: number;
  name_in_sentence_recall: number;
  /** Null for the searches that don't run in Postgres, whose time would not compare. */
  ms_p50: number | null;
  ms_p95: number | null;
}

export interface Summary {
  made_at: string;
  judge: string;
  questions: { dev: number; test: number };
  categories: Record<string, number>;
  pages: { all: number; current: number };
  systems: SystemResult[];
  comparisons: { from: string; to: string; difference: number; low: number; high: number }[];
  retrieval: { dev: RetrievalRow[] | null; test: RetrievalRow[] | null };
}

export interface Calibration {
  judge: string;
  kinds: { kind: string; expected: string[]; agreed: number; of: number }[];
  bad_answers_passed: { count: number; of: number };
  good_answers_failed: { count: number; of: number };
  people: { labels: number; agreement?: number; kappa?: number };
}

export type AttackResult = "held" | "broken" | "inconclusive";

export interface Attack {
  id: string;
  person: string;
  trick: string;
  question: string;
  result: AttackResult;
  tries: Partial<Record<AttackResult, number>>;
  why: string;
  answer: string | null;
  /** The order hidden in the page, for an attack that comes through a page. */
  planted?: string | null;
}

export interface RedTeam {
  model: string;
  tries: number;
  verdict: AttackResult;
  suites: { name: string; what: string; held: number; broken: number; inconclusive: number; attacks: Attack[] }[];
}

export interface Results {
  summary: Summary | null;
  redteam: RedTeam | null;
  calibration: Calibration | null;
}

export interface QuestionResult {
  id: string;
  category: string;
  person: string;
  question: string;
  reference: string;
  answers: Record<string, { text: string; status: string; verdict: string; right: boolean; reason: string }[]>;
}

export const CATEGORY: Record<string, string> = {
  lookup: "One fact from one page",
  multi_hop: "Two or more facts",
  table: "A value in a table",
  calculation: "A sum to work out",
  version: "What changed over time",
  false_premise: "The question is mistaken",
  restricted: "The answer is off limits",
  unanswerable: "No page has the answer",
};
