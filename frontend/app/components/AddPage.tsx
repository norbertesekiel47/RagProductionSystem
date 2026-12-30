"use client";

import { useEffect, useState } from "react";
import { api, ApiError } from "../lib/api";
import { ago, groupName } from "../lib/format";
import type { Job } from "../lib/types";
import { useApi } from "../lib/useApi";

const GROUPS = ["everyone", "people", "finance", "engineering", "security", "support"];
const STATUS: Record<string, string> = { queued: "Waiting", running: "Working", failed: "Failed" };
const done = (job: Job) => (job.removal ? "Removed" : "Added");

const slug = (title: string) =>
  title
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "");

/** For the admin: add a page, and watch the worker take it in. */
export function AddPage({ live, onAdded }: { live: boolean; onAdded: () => void }) {
  const { data, reload } = useApi<{ jobs: Job[] }>("/jobs");
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [from, setFrom] = useState(() => new Date().toISOString().slice(0, 10));
  const [group, setGroup] = useState("everyone");
  const [problem, setProblem] = useState("");
  const [sending, setSending] = useState(false);
  const jobs = data?.jobs ?? [];
  const waiting = jobs.some((job) => job.status === "queued" || job.status === "running");

  useEffect(() => {
    if (!waiting) return;
    const timer = setInterval(reload, 1000);
    return () => {
      clearInterval(timer);
      onAdded();
    };
  }, [waiting, reload, onAdded]);

  async function add(event: React.FormEvent) {
    event.preventDefault();
    setSending(true);
    setProblem("");
    try {
      await api("/documents", {
        method: "POST",
        body: { title, body, source: `added/${slug(title)}`, groups: [group], effective_from: from },
      });
      setTitle("");
      setBody("");
      reload();
    } catch (error) {
      setProblem(error instanceof ApiError ? error.message : "Could not send the page. Please try again.");
    } finally {
      setSending(false);
    }
  }

  return (
    <details className="add">
      <summary>Add a page</summary>
      <div className="add-body">
        <form onSubmit={(event) => void add(event)}>
          <label>
            Title
            <input required maxLength={150} value={title} onChange={(e) => setTitle(e.target.value)} />
          </label>
          <div className="pair">
            <label>
              Who can open it
              <select value={group} onChange={(e) => setGroup(e.target.value)}>
                {GROUPS.map((name) => (
                  <option key={name} value={name}>
                    {groupName(name)}
                  </option>
                ))}
              </select>
            </label>
            <label>
              In force from
              <input type="date" required value={from} onChange={(e) => setFrom(e.target.value)} />
            </label>
          </div>
          <label>
            Text, in Markdown
            <textarea required rows={7} maxLength={200_000} value={body} onChange={(e) => setBody(e.target.value)} />
          </label>
          <p className="note">
            A page with the same title and a later date replaces the older one. The older one can still be read, but only by
            people who can open the new one too.
          </p>
          {!live && (
            <p className="notice">
              Adding a page needs an OpenAI API key, to turn its text into vectors. None is set.
            </p>
          )}
          {problem && (
            <p className="notice bad" role="alert">
              {problem}
            </p>
          )}
          <button type="submit" className="primary" disabled={!live || sending || slug(title).length < 2 || !body.trim()}>
            Add the page
          </button>
        </form>
        <section aria-label="Recent jobs" aria-live="polite">
          <h2>Recent jobs</h2>
          {jobs.length === 0 && <p className="note">Nothing has been added or removed yet.</p>}
          <ul className="jobs">
            {jobs.slice(0, 6).map((job) => (
              <li key={job.id}>
                <b>{job.label}</b>
                <span className={`status ${job.status === "failed" ? "bad" : job.status === "done" ? "good" : "quiet"}`}>
                  {job.status === "done" ? done(job) : STATUS[job.status]}
                  {job.status === "running" && job.stage ? `: ${job.stage}` : ""}
                </span>
                <small>
                  {job.error ?? ago(job.created_at)}
                  {job.attempts > 1 && `, try ${job.attempts} of ${job.max_attempts}`}
                </small>
              </li>
            ))}
          </ul>
        </section>
      </div>
    </details>
  );
}
