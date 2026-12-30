"use client";

import { useEffect, useRef, useState } from "react";
import { ingestDocument, getDocuments, type DocumentItem } from "../lib/api";

const ALLOWED_EXTENSIONS = [".md", ".pdf", ".docx"];
const PHASES = ["parsing", "chunking", "embedding", "done"] as const;
type Phase = (typeof PHASES)[number] | "idle" | "error";

const tick = () => new Promise((resolve) => setTimeout(resolve, 0));

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function statusPill(status: string): string {
  const s = status.toLowerCase();
  if (s === "done" || s === "ready" || s === "indexed") return "pill pill-pass";
  if (s === "error" || s === "failed") return "pill pill-fail";
  if (s === "pending" || s === "processing") return "pill pill-warn";
  return "pill";
}

export default function IngestPage() {
  const [file, setFile] = useState<File | null>(null);
  const [phase, setPhase] = useState<Phase>("idle");
  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [started, setStarted] = useState(false);
  const [dragging, setDragging] = useState(false);
  const uploadingRef = useRef(false);

  async function refreshDocuments() {
    try {
      setDocuments(await getDocuments());
    } catch {
      // Listing is best-effort; ingest still works.
    }
  }

  useEffect(() => {
    let active = true;
    getDocuments()
      .then((docs) => {
        if (active) setDocuments(docs);
      })
      .catch(() => {
        // Listing is best-effort; ingest still works.
      });
    return () => {
      active = false;
    };
  }, []);

  async function handleUpload(event?: React.FormEvent) {
    event?.preventDefault();
    setError(null);
    setMessage(null);
    if (!file) {
      setError("Choose a file to upload first.");
      return;
    }
    const lower = file.name.toLowerCase();
    if (!ALLOWED_EXTENSIONS.some((ext) => lower.endsWith(ext))) {
      setError(`Unsupported file type. Allowed: ${ALLOWED_EXTENSIONS.join(", ")}`);
      return;
    }
    if (uploadingRef.current) return;
    uploadingRef.current = true;
    setStarted(true);

    try {
      setPhase("parsing");
      await tick();
      setPhase("chunking");
      await tick();
      setPhase("embedding");
      const result = await ingestDocument(file);
      setPhase("done");
      setMessage(result.deduplicated ? "Already ingested" : "Upload complete");
      await refreshDocuments();
    } catch (err) {
      setPhase("error");
      setError((err as Error).message || "Ingest failed");
    } finally {
      uploadingRef.current = false;
    }
  }

  function onDrop(event: React.DragEvent) {
    event.preventDefault();
    setDragging(false);
    const dropped = event.dataTransfer.files?.[0];
    if (dropped) {
      setFile(dropped);
      setMessage(null);
      setError(null);
    }
  }

  const currentIndex = PHASES.indexOf(phase as (typeof PHASES)[number]);

  return (
    <main className="ingest">
      <header className="page-header">
        <div className="page-header-titles">
          <h1>Ingest</h1>
          <p className="page-sub">
            Add documents to the knowledge base. Each upload is parsed, chunked, embedded, and
            versioned — re-uploading an identical file is deduplicated, not duplicated.
          </p>
        </div>
      </header>

      <div className="stack">
        <form className="panel" onSubmit={handleUpload}>
          <div className="panel-body">
            <label
              className={`dropzone${dragging ? " is-drag" : ""}`}
              onDragOver={(e) => {
                e.preventDefault();
                setDragging(true);
              }}
              onDragLeave={() => setDragging(false)}
              onDrop={onDrop}
            >
              <span className="dropzone-icon" aria-hidden="true">
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7">
                  <path strokeLinecap="round" strokeLinejoin="round" d="M12 15V4m0 0 3.5 3.5M12 4 8.5 7.5" />
                  <path strokeLinecap="round" strokeLinejoin="round" d="M4.5 14v3.5A2.5 2.5 0 0 0 7 20h10a2.5 2.5 0 0 0 2.5-2.5V14" />
                </svg>
              </span>
              <span className="dropzone-title">
                Drag a document here, or <span className="link">browse</span>
              </span>
              <span className="dropzone-hint">.md · .pdf · .docx</span>
              {file && (
                <span className="dropzone-file">
                  {file.name} <span className="mono">{formatBytes(file.size)}</span>
                </span>
              )}
              <input
                id="file-input"
                type="file"
                accept=".md,.pdf,.docx"
                onChange={(e) => {
                  setFile(e.target.files?.[0] ?? null);
                  setMessage(null);
                  setError(null);
                }}
              />
            </label>

            <div className="upload-actions">
              <button type="submit" className="btn-primary">
                Upload
              </button>
              {file && <span className="eyebrow">ready to ingest</span>}
            </div>

            {started && (
              <ol className="progress" data-testid="ingest-progress" aria-label="Ingestion progress">
                {PHASES.map((p, i) => {
                  const isActive = phase === p;
                  const isDone = currentIndex > i && currentIndex !== -1;
                  return (
                    <li
                      key={p}
                      className={isActive ? "phase-active" : isDone ? "phase-done" : ""}
                      data-active={isActive}
                    >
                      {p.charAt(0).toUpperCase() + p.slice(1)}
                    </li>
                  );
                })}
              </ol>
            )}

            {message && (
              <p className="info" role="status" style={{ marginTop: "1rem" }}>
                {message}
              </p>
            )}
            {error && (
              <p className="error" role="alert" style={{ marginTop: "1rem" }}>
                {error}
              </p>
            )}
          </div>
        </form>

        <section className="panel" aria-labelledby="docs-heading">
          <div className="panel-header">
            <span className="panel-title" id="docs-heading">
              Documents
            </span>
            <span className="panel-meta">
              {documents.length} {documents.length === 1 ? "file" : "files"}
            </span>
          </div>
          <div data-testid="document-list" className="document-list">
            {documents.length === 0 ? (
              <div className="doc-empty">
                <span className="doc-empty-icon" aria-hidden="true">
                  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6">
                    <path strokeLinecap="round" strokeLinejoin="round" d="M6 3.5h7L18 8v12.5H6Z" />
                    <path strokeLinecap="round" strokeLinejoin="round" d="M13 3.5V8h5" />
                  </svg>
                </span>
                <p>No documents yet.</p>
                <p className="eyebrow">upload a file above to get started</p>
              </div>
            ) : (
              <table>
                <thead>
                  <tr>
                    <th>Filename</th>
                    <th>Version</th>
                    <th>Status</th>
                    <th>Notes</th>
                  </tr>
                </thead>
                <tbody>
                  {documents.map((doc) => (
                    <tr key={doc.id} data-superseded={Boolean(doc.superseded_by)}>
                      <td>{doc.filename}</td>
                      <td className="num">v{doc.version}</td>
                      <td>
                        <span className={statusPill(doc.ingest_status)}>{doc.ingest_status}</span>
                      </td>
                      <td>{doc.superseded_by ? <span className="badge">superseded</span> : ""}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </section>
      </div>
    </main>
  );
}
