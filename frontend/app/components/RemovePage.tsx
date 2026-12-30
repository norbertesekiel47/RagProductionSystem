"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api, ApiError, pagePath } from "../lib/api";
import { day } from "../lib/format";
import type { HandbookPage, Job } from "../lib/types";

/** What happens to the other versions when this one goes. */
function after(page: HandbookPage): string {
  const at = page.versions.findIndex((version) => version.id === page.id);
  if (page.versions.length < 2) return "Nobody will find it any more.";
  const before = page.versions[at - 1];
  if (page.current && before) return `The version from ${day(before.effective_from)} will be in force again.`;
  return "Its other versions stay.";
}

/** For the admin: remove one version of a page. The worker does it, so this waits for its job. */
export function RemovePage({ page }: { page: HandbookPage }) {
  const router = useRouter();
  const [asking, setAsking] = useState(false);
  const [job, setJob] = useState("");
  const [sending, setSending] = useState(false);
  const [problem, setProblem] = useState("");
  const busy = sending || !!job;
  const version = page.versions.length > 1 ? "this version" : "this page";

  useEffect(() => {
    if (!job) return;
    const timer = setInterval(() => {
      api<{ jobs: Job[] }>("/jobs").then(
        ({ jobs }) => {
          const mine = jobs.find((one) => one.id === job);
          if (mine?.status === "done") router.push("/pages");
          if (mine?.status !== "failed") return;
          setProblem(`It could not be removed: ${mine.error ?? "the worker gave no reason"}.`);
          setJob("");
        },
        () => undefined,
      );
    }, 500);
    return () => clearInterval(timer);
  }, [job, router]);

  async function remove() {
    setProblem("");
    setSending(true);
    try {
      const { job_id } = await api<{ job_id: string }>(`/documents/${pagePath(page.id)}`, { method: "DELETE" });
      setJob(job_id);
    } catch (error) {
      setProblem(error instanceof ApiError ? error.message : "Could not remove it. Please try again.");
    } finally {
      setSending(false);
    }
  }

  return (
    <section className="remove" aria-label="Remove">
      {asking ? (
        <>
          <p>
            Remove {version}, in force from {day(page.effective_from)}? {after(page)} The text can&apos;t be brought back.
          </p>
          <div className="choices">
            <button type="button" className="danger" disabled={busy} onClick={() => void remove()}>
              {busy ? "Removing…" : "Remove it"}
            </button>
            <button type="button" disabled={busy} onClick={() => setAsking(false)}>
              Keep it
            </button>
          </div>
        </>
      ) : (
        <button type="button" onClick={() => setAsking(true)}>
          Remove {version}
        </button>
      )}
      {problem && (
        <p className="notice bad" role="alert">
          {problem}
        </p>
      )}
    </section>
  );
}
