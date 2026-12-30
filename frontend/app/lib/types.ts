// The shapes the API sends. See backend/app/api and backend/app/runs/answer.py.

export interface Person {
  id: string;
  name: string;
  title: string;
  groups: string[];
  is_admin: boolean;
}

export interface Session {
  user: Person | null;
  people: Person[];
  /** False when no API key is set: only recorded answers and plain search work then. */
  live: boolean;
  budget: { spent_usd: number; cap_usd: number };
  /** True on a public server: no adding pages, and visitors share the demo people. */
  public: boolean;
  /** How many pages each group has. Counts only, never titles. */
  library: { name: string; pages: number }[];
}

export interface Hit {
  chunk_id: string;
  document_id: string;
  title: string;
  heading: string;
  effective_from: string;
  current: boolean;
  snippet: string;
}

export interface Step {
  kind: "model" | "tool" | "check";
  name: string;
  input: Record<string, unknown>;
  output: Record<string, unknown>;
  duration_ms: number;
  tokens: number;
  cost_usd: number;
  error: string | null;
  hits: Hit[];
}

export interface Citation {
  chunk_id: string;
  quote: string;
  document_id: string;
  title: string;
  heading: string;
  effective_from: string;
  current: boolean;
  start: number;
  end: number;
}

export interface Sentence {
  text: string;
  citations: Citation[];
  calculation: string | null;
  problems: string[];
}

export type Status = "verified" | "unverified" | "not_found" | "stopped" | "cut_off" | "search_only";
export type Mode = "agent" | "plain" | "search";

export interface Answer {
  status: Status;
  sentences: Sentence[];
  notes: string[];
  text: string;
}

export interface Totals {
  input_tokens: number;
  output_tokens: number;
  cost_usd: number;
  latency_ms: number;
  model: string;
}

export interface FinalAnswer extends Answer {
  run_id: string;
  totals: Totals;
}

export interface PageSummary {
  id: string;
  source: string;
  title: string;
  groups: string[];
  effective_from: string;
  current: boolean;
  chars: number;
  passages: number;
}

export interface PassageRange {
  id: string;
  heading: string;
  kind: string;
  start_char: number;
  end_char: number;
}

export interface PageVersion {
  id: string;
  current: boolean;
  effective_from: string;
  effective_to: string | null;
}

export interface HandbookPage {
  id: string;
  source: string;
  title: string;
  url: string | null;
  groups: string[];
  effective_from: string;
  effective_to: string | null;
  /** In force today. A page can be added before it starts, so an open end is not enough. */
  current: boolean;
  body: string;
  passages: PassageRange[];
  versions: PageVersion[];
}

export interface Job {
  id: string;
  label: string;
  removal: boolean;
  status: string;
  stage: string;
  attempts: number;
  max_attempts: number;
  error: string | null;
  result: Record<string, unknown> | null;
  created_at: string;
  finished_at: string | null;
}

export interface RunSummary {
  id: string;
  question: string;
  mode: Mode;
  model: string;
  status: Status;
  recorded: boolean;
  cost_usd: number;
  latency_ms: number;
  created_at: string;
  tokens: number;
  asked_by: string;
  asked_by_title: string;
  steps: number;
}

export interface TraceStep {
  n: number;
  kind: Step["kind"];
  name: string;
  input: Record<string, unknown>;
  output: Record<string, unknown>;
  started_ms: number;
  duration_ms: number;
  input_tokens: number;
  output_tokens: number;
  cost_usd: number;
}

export interface TracePassage {
  chunk_id: string;
  document_id: string;
  title: string;
  heading: string;
  body: string;
  kind: string;
  effective_from: string;
  current: boolean;
}

export interface Run {
  id: string;
  question: string;
  mode: Mode;
  model: string;
  status: Status;
  recorded: boolean;
  answer: Answer;
  input_tokens: number;
  output_tokens: number;
  cost_usd: number;
  latency_ms: number;
  created_at: string;
  asked_by: string;
  asked_by_title: string;
  steps: TraceStep[];
  passages: Record<string, TracePassage>;
}
