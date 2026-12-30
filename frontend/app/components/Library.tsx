"use client";

import { useEffect, useMemo, useState } from "react";
import { api } from "../lib/api";
import { groupName } from "../lib/format";
import { useSession } from "../lib/session";
import type { PageSummary } from "../lib/types";
import { LockIcon } from "./icons";

interface Props {
  /** Pages the agent has read in this run. */
  read: Set<string>;
  cited: Set<string>;
  onOpen: (page: PageSummary) => void;
}

/** Every current page as a small sheet. The ones this person can't open are drawn as blanks. */
export function Library({ read, cited, onOpen }: Props) {
  const { session } = useSession();
  const user = session?.user;
  const [loaded, setLoaded] = useState<{ user: string; pages: PageSummary[] } | null>(null);
  const [named, setNamed] = useState<PageSummary | null>(null);

  useEffect(() => {
    if (!user) return;
    let left = false;
    api<{ documents: PageSummary[] }>("/documents").then(
      ({ documents }) => !left && setLoaded({ user: user.id, pages: documents.filter((page) => page.current) }),
      () => undefined,
    );
    return () => {
      left = true;
    };
  }, [user]);

  const shelves = useMemo(() => {
    const pages = loaded && loaded.user === user?.id ? loaded.pages : [];
    return (session?.library ?? []).map((group) => ({
      ...group,
      open: user?.groups.includes(group.name) ?? false,
      sheets: pages.filter((page) => page.groups[0] === group.name),
    }));
  }, [loaded, session, user]);

  if (!session || !user) return null;
  const all = session.library.reduce((sum, group) => sum + group.pages, 0);
  const open = shelves.reduce((sum, shelf) => sum + (shelf.open ? shelf.pages : 0), 0);

  return (
    <section className="library" aria-label="The library">
      <header>
        <h2>
          {user.name} can open {open} of {all} pages
        </h2>
        <p className="note">
          {named ? named.title : "The database hides the rest, so the agent never sees them either."}
        </p>
      </header>
      {shelves.map((shelf) => (
        <div key={shelf.name} className={`shelf${shelf.open ? "" : " locked"}`}>
          <h3>
            {groupName(shelf.name)}
            {!shelf.open && <LockIcon />}
            {!shelf.open && <span className="sr-only">, {shelf.pages} pages this person can&apos;t open</span>}
          </h3>
          <ul>
            {Array.from({ length: shelf.pages }, (_, n) => {
              const page = shelf.open ? shelf.sheets[n] : undefined;
              if (!page) return <li key={n} className="sheet" aria-hidden="true" />;
              const state = cited.has(page.id) ? " cited" : read.has(page.id) ? " read" : "";
              return (
                <li key={n}>
                  <button
                    type="button"
                    className={`sheet${state}`}
                    aria-label={page.title}
                    onClick={() => onOpen(page)}
                    onPointerEnter={() => setNamed(page)}
                    onPointerLeave={() => setNamed(null)}
                    onFocus={() => setNamed(page)}
                    onBlur={() => setNamed(null)}
                  />
                </li>
              );
            })}
          </ul>
        </div>
      ))}
      <p className="legend note">
        <span className="sheet read" aria-hidden="true" /> read for this question
        <span className="sheet cited" aria-hidden="true" /> quoted in the answer
      </p>
    </section>
  );
}
