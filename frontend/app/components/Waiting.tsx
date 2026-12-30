"use client";

import { useSession } from "../lib/session";

/** Grey lines where the content will be. They wait a moment before they show, so a quick reply doesn't flash. */
export function Loading() {
  return (
    <div className="loading" role="status">
      <span className="sr-only">Loading</span>
      {[82, 64, 74, 58, 69].map((width) => (
        <span key={width} style={{ width: `${width}%` }} />
      ))}
    </div>
  );
}

export function Problem({ text, onRetry }: { text: string; onRetry: () => void }) {
  return (
    <div className="notice bad problem" role="alert">
      <p>{text}</p>
      <button type="button" onClick={onRetry}>
        Try again
      </button>
    </div>
  );
}

/** Above every screen while the server can't be reached, so no screen has to say it for itself. */
export function Connection() {
  const { problem, refresh } = useSession();
  return problem ? <Problem text={problem} onRetry={() => void refresh()} /> : null;
}
