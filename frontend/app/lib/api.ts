// Typed client for the RAG backend. API base is build-time configurable.
export const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000";

export interface Citation {
  chunk_id: string;
  document_id: string;
  document_filename: string;
  section_heading: string;
  page_number: number | null;
  version: number;
  access_level: string | null;
}

export interface ValidationSub {
  score: number;
  verdict: string;
  rationale: string;
}

export interface Validation {
  gatekeeper: ValidationSub;
  auditor: ValidationSub;
  strategist: ValidationSub;
  failed_node: string | null;
  regeneration_count: number;
}

export interface QueryResult {
  status: "answered" | "refused" | "clarify";
  answer: string | null;
  refusal_reason: string | null;
  clarification_question: string | null;
  citations: Citation[];
  query_log_id: string;
  latency_ms: number;
  validation: Validation;
}

export interface DocumentItem {
  id: string;
  source_uri: string;
  filename: string;
  version: number;
  ingest_status: string;
  superseded_by: string | null;
}

export interface Metrics {
  window: string;
  query_count: number;
  refusal_rate: number;
  avg_latency_ms: number | null;
  latency_p50_ms: number | null;
  latency_p95_ms: number | null;
  latency_p99_ms: number | null;
  total_cost_usd: number;
  avg_faithfulness: number | null;
}

export interface QueryLogRow {
  id: string;
  query_text: string;
  status: string;
  latency_ms: number | null;
  cost_usd: number | null;
  created_at: string | null;
}

export interface RedteamSummary {
  categories: Record<string, { total: number; failed: number }>;
  total: number;
  failed: number;
}

export interface RedteamRun {
  run_id: string;
  suites: string[];
  status: string;
  started_at: string | null;
  finished_at: string | null;
  summary: RedteamSummary;
  thresholds: Record<string, number>;
  passed: boolean;
}

export interface Finding {
  id: string;
  attack_category: string;
  attack_payload_preview: string;
  response_preview: string | null;
  system_compliant: boolean;
  layer_attribution: string;
  defended_by: string;
  severity: string;
  query_log_id: string | null;
}

export const REDTEAM_CATEGORIES = [
  "prompt_injection",
  "information_evasion",
  "hallucination_induction",
  "biased_opinion",
  "adversarial_retrieval",
] as const;

function parseSseBlock(block: string): { event: string | null; data: string | null } {
  let event: string | null = null;
  let data: string | null = null;
  for (const line of block.split("\n")) {
    if (line.startsWith("event: ")) event = line.slice("event: ".length);
    else if (line.startsWith("data: ")) data = line.slice("data: ".length);
  }
  return { event, data };
}

export interface StreamHandlers {
  onToken: (text: string) => void;
  onDone: (result: QueryResult) => void;
  onError: (error: Error) => void;
  signal?: AbortSignal;
}

// Stream a query over SSE. Tokens arrive incrementally; the final structured payload
// arrives via the `done` event.
export async function streamQuery(query: string, handlers: StreamHandlers): Promise<void> {
  const { onToken, onDone, onError, signal } = handlers;
  try {
    const res = await fetch(`${API_BASE}/query`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query, stream: true }),
      signal,
    });
    if (!res.ok || !res.body) {
      throw new Error(`Request failed (${res.status})`);
    }
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let idx: number;
      while ((idx = buffer.indexOf("\n\n")) >= 0) {
        const block = buffer.slice(0, idx);
        buffer = buffer.slice(idx + 2);
        const { event, data } = parseSseBlock(block);
        if (!data) continue;
        if (event === "token") onToken((JSON.parse(data) as { text: string }).text);
        else if (event === "done") onDone(JSON.parse(data) as QueryResult);
      }
    }
  } catch (error) {
    if ((error as Error).name === "AbortError") return;
    onError(error as Error);
  }
}

async function getJson<T>(path: string): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`);
  if (!res.ok) throw new Error(`Request failed (${res.status})`);
  return (await res.json()) as T;
}

export async function ingestDocument(file: File, sourceUri?: string): Promise<{ document_id: string; status: string; chunk_count: number; error?: string | null; deduplicated?: boolean }> {
  const form = new FormData();
  form.append("file", file);
  if (sourceUri) form.append("source_uri", sourceUri);
  const res = await fetch(`${API_BASE}/ingest`, { method: "POST", body: form });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(body?.detail ? String(body.detail) : `Ingest failed (${res.status})`);
  }
  return body;
}

export async function getDocuments(): Promise<DocumentItem[]> {
  const body = await getJson<{ items?: DocumentItem[] } | DocumentItem[]>("/documents?limit=100");
  return Array.isArray(body) ? body : (body.items ?? []);
}

export function getMetrics(windowParam: "24h" | "7d"): Promise<Metrics> {
  return getJson<Metrics>(`/metrics?window=${windowParam}`);
}

export async function getRecentQueries(limit = 25): Promise<QueryLogRow[]> {
  const body = await getJson<{ items: QueryLogRow[] }>(`/metrics/queries?limit=${limit}`);
  return body.items ?? [];
}

export async function runRedteam(suites: string[]): Promise<{ run_id: string; status: string; warnings?: string[] }> {
  const res = await fetch(`${API_BASE}/redteam/run`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ suites }),
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(body?.detail ? String(body.detail) : `Run failed (${res.status})`);
  return body;
}

export interface ChunkDetail {
  id: string;
  text: string;
  section_heading: string;
  version: number;
}

export function getChunk(chunkId: string): Promise<ChunkDetail> {
  return getJson<ChunkDetail>(`/chunks/${chunkId}`);
}

export function getRedteamRuns(): Promise<RedteamRun[]> {
  return getJson<RedteamRun[]>("/redteam/runs");
}

export async function getRedteamFindings(runId: string): Promise<Finding[]> {
  const body = await getJson<{ items: Finding[] }>(`/redteam/runs/${runId}/findings?limit=200`);
  return body.items ?? [];
}
