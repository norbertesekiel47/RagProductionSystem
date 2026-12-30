"use client";

import { useEffect, useState } from "react";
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

/** What went wrong. It has a button only when trying again can help. */
export function Problem({ text, onRetry }: { text: string; onRetry?: () => void }) {
  return (
    <div className="notice bad problem" role="alert">
      <p>{text}</p>
      {onRetry && (
        <button type="button" onClick={onRetry}>
          Try again
        </button>
      )}
    </div>
  );
}

/** Above every screen while the server can't be reached, so no screen has to say it for itself. */
export function Connection() {
  const { problem, refresh } = useSession();
  return problem ? <Problem text={problem} onRetry={() => void refresh()} /> : null;
}

const PATIENCE_S = 90;

/** A way to try again. While the server would still say no, it counts down. A limit that lasts for hours gets no
    button, because the message beside it says when it ends. */
export function AskAgain({ notBefore, onClick }: { notBefore: number; onClick: () => void }) {
  const [now, setNow] = useState(() => Date.now());
  const left = Math.max(0, Math.ceil((notBefore - now) / 1000));
  useEffect(() => {
    if (left === 0) return;
    const tick = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(tick);
  }, [left]);
  if (left > PATIENCE_S) return null;
  return (
    <button type="button" disabled={left > 0} onClick={onClick}>
      {left > 0 ? `Ask again in ${left} s` : "Ask again"}
    </button>
  );
}
