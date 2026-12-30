"use client";

import { useEffect, useRef, useState } from "react";
import {
  streamQuery,
  getChunk,
  type Citation,
  type QueryResult,
  type Validation,
} from "./lib/api";

interface Message {
  id: string;
  role: "user" | "assistant";
  content: string;
  citations: Citation[];
  status?: QueryResult["status"];
  validation?: Validation;
  latencyMs?: number;
  queryLogId?: string;
  streaming?: boolean;
  stopped?: boolean;
}

const EXAMPLES = [
  { text: "What is the refund window?", tag: "lookup", refuse: false },
  { text: "Compare parental leave between the US and UK policies", tag: "multi-step", refuse: false },
  { text: "Who is the CEO?", tag: "expect refusal", refuse: true },
];

const VALIDATORS = [
  { key: "gatekeeper", name: "Gatekeeper", note: "query ↔ response alignment" },
  { key: "auditor", name: "Auditor", note: "faithfulness & traceability" },
  { key: "strategist", name: "Strategist", note: "caveats & freshness" },
] as const;

let counter = 0;
const nextId = () => `m-${counter++}`;

const isPass = (verdict: string) => verdict.toLowerCase() === "pass";

function CitationChip({ citation }: { citation: Citation }) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function toggle() {
    const next = !open;
    setOpen(next);
    if (next && text === null && error === null) {
      try {
        const chunk = await getChunk(citation.chunk_id);
        setText(chunk.text);
      } catch {
        setError("Could not load the source chunk.");
      }
    }
  }

  return (
    <span className="cite-wrap">
      <button type="button" className="cite" onClick={toggle} aria-expanded={open}>
        <span className="cite-doc">{citation.document_filename}</span>
        <span className="cite-sec">§{citation.section_heading}</span>
        <span className="cite-ver">v{citation.version}</span>
      </button>
      {open && (
        <span className="cite-panel">
          <span className="cite-panel-meta">
            <span>§{citation.section_heading}</span>
            <span>v{citation.version}</span>
            {citation.page_number !== null && <span>p.{citation.page_number}</span>}
            {citation.access_level && <span>{citation.access_level}</span>}
          </span>
          <span className="cite-panel-text">{error ?? text ?? "Loading source…"}</span>
        </span>
      )}
    </span>
  );
}

function VerificationTrail({ message }: { message: Message }) {
  const v = message.validation;
  if (!v) return null;

  const allPass = VALIDATORS.every((row) => isPass(v[row.key].verdict));
  const refused = message.status === "refused";
  const clarify = message.status === "clarify";

  let glyph = "✓";
  let glyphClass = "glyph-pass";
  let label = "Verified against sources";
  if (refused) {
    glyph = "✕";
    glyphClass = "glyph-fail";
    label = v.failed_node ? `Stopped at ${v.failed_node}` : "Stopped by validation";
  } else if (clarify) {
    glyph = "?";
    glyphClass = "glyph-warn";
    label = "Clarification requested";
  } else if (!allPass) {
    glyph = "!";
    glyphClass = "glyph-warn";
    label = "Verified with caveats";
  }

  return (
    <details className="trail">
      <summary>
        <span className="trail-verdict">
          <span className={`glyph ${glyphClass}`} aria-hidden="true">
            {glyph}
          </span>
          {label}
        </span>
        <span className="trail-meta">
          {v.regeneration_count > 0 && <span>regenerated {v.regeneration_count}×</span>}
          {typeof message.latencyMs === "number" && <span>{message.latencyMs} ms</span>}
          <svg
            className="trail-chevron"
            width="12"
            height="12"
            viewBox="0 0 12 12"
            fill="none"
            stroke="currentColor"
            strokeWidth="1.6"
            aria-hidden="true"
          >
            <path strokeLinecap="round" strokeLinejoin="round" d="m3 4.5 3 3 3-3" />
          </svg>
        </span>
      </summary>
      <div className="trail-body">
        {VALIDATORS.map((row) => {
          const sub = v[row.key];
          const pass = isPass(sub.verdict);
          return (
            <div className="validator" key={row.key}>
              <span className="validator-name">
                <span className={`vdot ${pass ? "vdot-pass" : "vdot-fail"}`} aria-hidden="true" />
                {row.name}
              </span>
              <span className="validator-score">
                {sub.verdict} · {sub.score.toFixed(2)}
              </span>
              <span className="validator-rationale">{sub.rationale || row.note}</span>
            </div>
          );
        })}
        {message.queryLogId && (
          <p className="trail-note mono">log {message.queryLogId}</p>
        )}
      </div>
    </details>
  );
}

function AssistantTurn({ message }: { message: Message }) {
  const streaming = message.streaming;
  const hasContent = message.content.length > 0;

  if (message.status === "refused") {
    return (
      <article className="turn turn-assistant answer">
        <div className="state-block state-refused">
          <p className="state-head">
            <span aria-hidden="true">⊘</span> Can&apos;t answer from the sources
          </p>
          <p className="state-text">{message.content}</p>
        </div>
        <VerificationTrail message={message} />
      </article>
    );
  }

  if (message.status === "clarify") {
    return (
      <article className="turn turn-assistant answer">
        <div className="state-block state-clarify">
          <p className="state-head">
            <span aria-hidden="true">↗</span> One thing first
          </p>
          <p className="state-text">{message.content}</p>
        </div>
        <VerificationTrail message={message} />
      </article>
    );
  }

  return (
    <article className="turn turn-assistant answer">
      <p className="answer-label">
        <span className="dot" aria-hidden="true" />
        Answer
      </p>
      {streaming && !hasContent ? (
        <span className="working">
          <span className="pulse" aria-hidden="true" />
          Retrieving, reasoning, and validating…
        </span>
      ) : (
        <div className="answer-body">
          {message.content}
          {streaming && <span className="caret" aria-hidden="true" />}
          {message.stopped && <span className="trail-note"> — stopped</span>}
        </div>
      )}
      {message.citations.length > 0 && (
        <div className="citations">
          {message.citations.map((c) => (
            <CitationChip key={c.chunk_id} citation={c} />
          ))}
        </div>
      )}
      {!streaming && <VerificationTrail message={message} />}
    </article>
  );
}

export default function Home() {
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const loadingRef = useRef(false);
  const abortRef = useRef<AbortController | null>(null);
  const activeIdRef = useRef<string | null>(null);
  const listRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const list = listRef.current;
    if (list && typeof list.scrollTo === "function") {
      list.scrollTo({ top: list.scrollHeight });
    }
  }, [messages]);

  useEffect(() => () => abortRef.current?.abort(), []);

  function send(raw: string) {
    const text = raw.trim();
    if (!text || loadingRef.current) return;

    loadingRef.current = true;
    setLoading(true);
    setError(null);
    setInput("");

    const assistantId = nextId();
    activeIdRef.current = assistantId;
    setMessages((prev) => [
      ...prev,
      { id: nextId(), role: "user", content: text, citations: [] },
      { id: assistantId, role: "assistant", content: "", citations: [], streaming: true },
    ]);

    const controller = new AbortController();
    abortRef.current = controller;

    function finish() {
      loadingRef.current = false;
      activeIdRef.current = null;
      setLoading(false);
    }

    void streamQuery(text, {
      signal: controller.signal,
      onToken: (token) => {
        setMessages((prev) =>
          prev.map((m) => (m.id === assistantId ? { ...m, content: m.content + token } : m)),
        );
      },
      onDone: (result) => {
        const visible =
          result.answer ?? result.refusal_reason ?? result.clarification_question ?? "";
        setMessages((prev) =>
          prev.map((m) =>
            m.id === assistantId
              ? {
                  ...m,
                  content: visible,
                  citations: result.citations,
                  status: result.status,
                  validation: result.validation,
                  latencyMs: result.latency_ms,
                  queryLogId: result.query_log_id,
                  streaming: false,
                }
              : m,
          ),
        );
        finish();
      },
      onError: (err) => {
        setError(err.message || "Something went wrong. Please try again.");
        setMessages((prev) => prev.filter((m) => m.id !== assistantId));
        finish();
      },
    });
  }

  function handleSubmit(event?: React.FormEvent) {
    event?.preventDefault();
    send(input);
  }

  function handleStop() {
    abortRef.current?.abort();
    const assistantId = activeIdRef.current;
    setMessages((prev) =>
      prev.flatMap((m) => {
        if (m.id !== assistantId) return [m];
        if (m.content.length === 0) return [];
        return [{ ...m, streaming: false, stopped: true }];
      }),
    );
    loadingRef.current = false;
    activeIdRef.current = null;
    setLoading(false);
  }

  const canSend = input.trim().length > 0 && !loading;
  const empty = messages.length === 0;

  return (
    <main className="chat">
      <div className="chat-col">
        <header className="page-header">
          <div className="page-header-titles">
            <h1>Chat</h1>
            <p className="page-sub">
              Ask the knowledge base. Every answer is cited to its source and validated before it
              reaches you — and the system says &ldquo;I can&apos;t answer that&rdquo; rather than
              guess.
            </p>
          </div>
        </header>

        <div className="thread" ref={listRef} aria-live="polite">
          {empty && (
            <section className="empty">
              <h2>What would you like to know?</h2>
              <p>
                Answers come only from documents you&apos;ve ingested. Try one to see a citation, a
                multi-step answer, and a confident refusal.
              </p>
              <div className="examples">
                <span className="examples-label">Try asking</span>
                {EXAMPLES.map((ex) => (
                  <button
                    key={ex.text}
                    type="button"
                    className="example"
                    onClick={() => send(ex.text)}
                  >
                    <span className="example-q">{ex.text}</span>
                    <span className={`example-tag${ex.refuse ? " is-refuse" : ""}`}>{ex.tag}</span>
                  </button>
                ))}
              </div>
            </section>
          )}

          {messages.map((m) =>
            m.role === "user" ? (
              <div className="turn turn-user" key={m.id}>
                <div className="prompt">{m.content}</div>
              </div>
            ) : (
              <AssistantTurn message={m} key={m.id} />
            ),
          )}
        </div>

        {error && (
          <p className="banner banner-error" role="alert">
            {error}
          </p>
        )}

        <form className="composer" onSubmit={handleSubmit}>
          <label htmlFor="chat-input" className="sr-only">
            Your question
          </label>
          <input
            id="chat-input"
            className="composer-input"
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Ask a question about your documents…"
            autoComplete="off"
          />
          {loading ? (
            <button type="button" className="btn-stop" onClick={handleStop}>
              <span className="stop-sq" aria-hidden="true" />
              Stop
            </button>
          ) : (
            <button type="submit" className="btn-primary" disabled={!canSend}>
              Send
            </button>
          )}
        </form>
      </div>
    </main>
  );
}
