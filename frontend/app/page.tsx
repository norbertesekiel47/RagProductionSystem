"use client";

import { useEffect, useState } from "react";

interface HealthResponse {
  status: string;
  db: boolean;
  openai: boolean;
  reranker: boolean;
}

const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000";

export default function Home() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    fetch(`${API_BASE}/health`)
      .then((res) => res.json())
      .then((data: HealthResponse) => {
        if (!cancelled) {
          setHealth(data);
          setError(null);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setError("Backend unreachable");
          setHealth(null);
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <main>
      <h1>RAG System</h1>
      {error && <p data-testid="backend-status">{error}</p>}
      {health && (
        <div data-testid="backend-status">
          <p>Backend reachable</p>
          <p>DB: {health.db ? "connected" : "unavailable"}</p>
          <p>OpenAI: {health.openai ? "connected" : "unavailable"}</p>
        </div>
      )}
      {!error && !health && <p data-testid="backend-status">Checking backend&hellip;</p>}
    </main>
  );
}
