"use client";

import { useEffect, useRef, useState } from "react";
import { streamQuery, getChunk, type Citation, type QueryResult } from "./lib/api";

interface Message {
  id: string;
  role: "user" | "assistant";
  content: string;
  citations: Citation[];
  status?: QueryResult["status"];
}

let counter = 0;
const nextId = () => `m-${counter++}`;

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
        setError("Could not load chunk");
      }
    }
  }

  return (
    <span className="citation">
      <button type="button" className="citation-chip" onClick={toggle} aria-expanded={open}>
        <strong>{citation.document_filename}</strong>
        <span> · {citation.section_heading}</span>
        <span> · v{citation.version}</span>
      </button>
      {open && (
        <span className="citation-panel">
          <span className="citation-meta">
            {citation.section_heading} · v{citation.version}
          </span>
          <span className="citation-text">{error ?? text ?? "Loading…"}</span>
        </span>
      )}
    </span>
  );
}

export default function Home() {
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const loadingRef = useRef(false);
  const abortRef = useRef<AbortController | null>(null);
  const listRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const list = listRef.current;
    if (list && typeof list.scrollTo === "function") {
      list.scrollTo({ top: list.scrollHeight });
    }
  }, [messages]);

  useEffect(() => {
    return () => abortRef.current?.abort();
  }, []);

  async function handleSubmit(event?: React.FormEvent) {
    event?.preventDefault();
    const text = input.trim();
    if (!text || loadingRef.current) return;

    loadingRef.current = true;
    setLoading(true);
    setError(null);
    setInput("");

    const assistantId = nextId();
    setMessages((prev) => [
      ...prev,
      { id: nextId(), role: "user", content: text, citations: [] },
      { id: assistantId, role: "assistant", content: "", citations: [] },
    ]);

    const controller = new AbortController();
    abortRef.current = controller;

    await streamQuery(text, {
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
              ? { ...m, content: visible, citations: result.citations, status: result.status }
              : m,
          ),
        );
        loadingRef.current = false;
        setLoading(false);
      },
      onError: (err) => {
        setError(err.message || "Something went wrong");
        setMessages((prev) => prev.filter((m) => m.id !== assistantId));
        loadingRef.current = false;
        setLoading(false);
      },
    });
  }

  const canSend = input.trim().length > 0 && !loading;

  return (
    <main className="chat">
      <h1>Chat</h1>

      <div className="messages" ref={listRef} aria-live="polite">
        {messages.length === 0 && (
          <p className="empty-state">
            Ask a question about your documents. Need to add some first? Visit the Ingest page.
          </p>
        )}
        {messages.map((m) => (
          <div key={m.id} className={`bubble bubble-${m.role}`}>
            <p className="bubble-text">{m.content || (loading && m.role === "assistant" ? "Thinking…" : "")}</p>
            {m.citations.length > 0 && (
              <div className="citations">
                {m.citations.map((c) => (
                  <CitationChip key={c.chunk_id} citation={c} />
                ))}
              </div>
            )}
          </div>
        ))}
        {loading && <p className="loading-indicator" role="status">Thinking…</p>}
      </div>

      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}

      <form className="composer" onSubmit={handleSubmit}>
        <label htmlFor="chat-input" className="sr-only">
          Your question
        </label>
        <input
          id="chat-input"
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Ask a question…"
          autoComplete="off"
        />
        <button type="submit" disabled={!canSend}>
          Send
        </button>
      </form>
    </main>
  );
}
