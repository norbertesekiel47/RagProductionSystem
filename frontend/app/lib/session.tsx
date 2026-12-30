"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { actAs, api, ApiError, signIn as signInAs } from "./api";
import type { Session } from "./types";

interface SessionValue {
  session: Session | null;
  /** Set while the server can't be reached. It is tried again every few seconds. */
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
const RETRY_MS = 4_000;
/** 502 is this site's own reply when there is no server behind it. */
const saying = (error: unknown) =>
  error instanceof ApiError && error.status !== 502
    ? error.message
    : "The app can't reach its server. It tries again every few seconds.";

async function load(): Promise<Session> {
  const session = await api<Session>("/session");
  if (session.people.length === 0) return session;
  // A tab that is loaded again is still the same person. A new one is whoever is signed in, and a first visit has
  // nobody yet: start as someone, so the first question can be asked at once.
  const wanted = [tabPerson(), session.user?.id, FIRST_PERSON, session.people[0].id];
  const id = wanted.find((one) => session.people.some((person) => person.id === one)) ?? session.people[0].id;
  if (session.user?.id === id) {
    remember(id);
    return session;
  }
  await signInAs(id);
  remember(id);
  return api<Session>("/session");
}

const TAB = "person";

/** Kept for this tab only, over a reload. Some browsers block storage, and then a reload follows the cookie. */
function tabPerson(): string | null {
  try {
    return sessionStorage.getItem(TAB);
  } catch {
    return null;
  }
}

function remember(id: string) {
  actAs(id);
  try {
    sessionStorage.setItem(TAB, id);
  } catch {
    /* blocked */
  }
}

export function SessionProvider({ children }: { children: React.ReactNode }) {
  const [session, setSession] = useState<Session | null>(null);
  const [problem, setProblem] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      setSession(await load());
      setProblem(null);
    } catch (error) {
      setProblem(saying(error));
    }
  }, []);

  const signIn = useCallback(async (userId: string) => {
    await signInAs(userId);
    remember(userId);
    setSession(await api<Session>("/session"));
  }, []);

  useEffect(() => {
    let left = false;
    load().then(
      (loaded) => !left && setSession(loaded),
      (error: unknown) => !left && setProblem(saying(error)),
    );
    return () => {
      left = true;
    };
  }, []);

  useEffect(() => {
    if (!problem) return;
    const again = window.setInterval(() => void refresh(), RETRY_MS);
    return () => window.clearInterval(again);
  }, [problem, refresh]);

  const value = useMemo(() => ({ session, problem, signIn, refresh }), [session, problem, signIn, refresh]);
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}
