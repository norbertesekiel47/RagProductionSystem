"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { api, ApiError } from "./api";
import type { Session } from "./types";

interface SessionValue {
  session: Session | null;
  /** Set when the backend cannot be reached at all. */
  problem: string | null;
  signIn: (userId: string) => Promise<void>;
  refresh: () => Promise<void>;
}

const SessionContext = createContext<SessionValue>({
  session: null,
  problem: null,
  signIn: async () => {},
  refresh: async () => {},
});

export const useSession = () => useContext(SessionContext);

const FIRST_PERSON = "security_engineer";

async function load(): Promise<Session> {
  const session = await api<Session>("/session");
  if (session.user || session.people.length === 0) return session;
  // A first visit has nobody signed in. Start as someone, so the first question can be asked at once.
  const first = session.people.find((person) => person.id === FIRST_PERSON) ?? session.people[0];
  await api("/session", { method: "POST", body: { user_id: first.id } });
  return api<Session>("/session");
}

export function SessionProvider({ children }: { children: React.ReactNode }) {
  const [session, setSession] = useState<Session | null>(null);
  const [problem, setProblem] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      setSession(await load());
      setProblem(null);
    } catch (error) {
      setProblem(error instanceof ApiError ? error.message : "The backend is not answering. Is it running?");
    }
  }, []);

  const signIn = useCallback(async (userId: string) => {
    await api("/session", { method: "POST", body: { user_id: userId } });
    setSession(await api<Session>("/session"));
  }, []);

  useEffect(() => {
    let left = false;
    load().then(
      (loaded) => !left && setSession(loaded),
      (error: unknown) =>
        !left &&
        setProblem(error instanceof ApiError ? error.message : "The backend is not answering. Is it running?"),
    );
    return () => {
      left = true;
    };
  }, []);

  const value = useMemo(() => ({ session, problem, signIn, refresh }), [session, problem, signIn, refresh]);
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}
