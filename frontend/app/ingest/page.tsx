"use client";

import { useEffect, useRef, useState } from "react";
import { ingestDocument, getDocuments, type DocumentItem } from "../lib/api";

const ALLOWED_EXTENSIONS = [".md", ".pdf", ".docx"];
const PHASES = ["parsing", "chunking", "embedding", "done"] as const;
type Phase = (typeof PHASES)[number] | "idle" | "error";

const tick = () => new Promise((resolve) => setTimeout(resolve, 0));

export default function IngestPage() {
  const [file, setFile] = useState<File | null>(null);
  const [phase, setPhase] = useState<Phase>("idle");
  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [started, setStarted] = useState(false);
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

  return (
    <main className="ingest">
      <h1>Ingest Documents</h1>

      <form className="upload-form" onSubmit={handleUpload}>
        <label htmlFor="file-input">Choose a document (.md, .pdf, .docx)</label>
        <input
          id="file-input"
          type="file"
          accept=".md,.pdf,.docx"
          onChange={(e) => setFile(e.target.files?.[0] ?? null)}
        />
        <button type="submit">Upload</button>
      </form>

      {started && (
        <ol className="progress" data-testid="ingest-progress" aria-label="Ingestion progress">
          {PHASES.map((p) => (
            <li key={p} className={phase === p ? "phase-active" : ""} data-active={phase === p}>
              {p.charAt(0).toUpperCase() + p.slice(1)}
            </li>
          ))}
        </ol>
      )}

      {message && (
        <p className="info" role="status">
          {message}
        </p>
      )}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}

      <section aria-labelledby="docs-heading">
        <h2 id="docs-heading">Documents</h2>
        <div data-testid="document-list" className="document-list">
          {documents.length === 0 ? (
            <p className="empty-state">No documents yet.</p>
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
                    <td>v{doc.version}</td>
                    <td>{doc.ingest_status}</td>
                    <td>{doc.superseded_by ? <span className="badge">superseded</span> : ""}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </section>
    </main>
  );
}
