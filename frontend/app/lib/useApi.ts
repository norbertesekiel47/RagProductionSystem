"use client";

import { useCallback, useEffect, useState } from "react";
import { api, ApiError } from "./api";
import { useSession } from "./session";

interface Loaded<T> {
  data: T | null;
  problem: string;
  /** There is no such thing for this person, so trying again can't help. */
  missing: boolean;
  /** Nothing to show yet, and nothing has gone wrong. */
  loading: boolean;
  reload: () => void;
}

/** Read something from the API as the person who is signed in, and read it again when that changes. `as` reads it as
    someone else, without signing them in. */
export function useApi<T>(path: string | null, as?: string): Loaded<T> {
  const { session, problem: unreachable } = useSession();
  const userId = session?.user ? (as ?? session.user.id) : undefined;
  const key = userId && path ? `${userId} ${path}` : null;
  const [state, setState] = useState<{ key: string; data: T | null; problem: string; missing?: boolean } | null>(null);
  const [round, setRound] = useState(0);

  useEffect(() => {
    if (!key || !path) return;
    let left = false;
    api<T>(path, { as: userId }).then(
      (data) => !left && setState({ key, data, problem: "" }),
      (error: unknown) =>
        !left &&
        setState({
          key,
          data: null,
          problem: error instanceof ApiError ? error.message : "Could not load this.",
          missing: error instanceof ApiError && error.status === 404,
        }),
    );
    return () => {
      left = true;
    };
  }, [key, path, userId, round]);

  const reload = useCallback(() => setRound((n) => n + 1), []);
  // What was read for someone else is never shown while the next person's copy loads.
  const mine = state?.key === key ? state : null;
  return {
    data: mine?.data ?? null,
    problem: mine?.problem ?? "",
    missing: mine?.missing ?? false,
    loading: !mine && !unreachable,
    reload,
  };
}
