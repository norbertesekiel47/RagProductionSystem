"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { api } from "../lib/api";
import { groupName, plural, reach } from "../lib/format";
import { useSession } from "../lib/session";
import type { PageSummary } from "../lib/types";
import { LockIcon } from "./icons";
import { Loading } from "./Waiting";

interface Props {
  /** Pages the agent has read in this run. */
  read: Set<string>;
  cited: Set<string>;
  onOpen: (page: PageSummary) => void;
}

interface Loaded {
  user: string;
  pages: PageSummary[];
  /** True the first time this person's pages are laid out. */
  fresh: boolean;
}

/** Kept while a page is open, so that the shelf is back at once when it closes. */
let last: Loaded | null = null;

/** Which sheet the arrow keys go to. The shelves are one stop for the Tab key, and arrows move inside them. */
function neighbour(sheets: HTMLElement[], key: string): HTMLElement | undefined {
  const at = sheets.indexOf(document.activeElement as HTMLElement);
  const steps: Record<string, number> = { ArrowRight: at + 1, ArrowDown: at + 1, ArrowLeft: at - 1, ArrowUp: at - 1 };
  if (key === "Home") return sheets[0];
  if (key === "End") return sheets[sheets.length - 1];
  return key in steps ? sheets[steps[key]] : undefined;
}

/** Every current page as a small sheet. The ones this person can't open are drawn as blanks. The sheets are too small
    for a finger and have no name without a mouse, so on a phone or a tablet it is a list of the groups. */
export function Library({ read, cited, onOpen }: Props) {
  const { session } = useSession();
  const user = session?.user;
  const [loaded, setLoaded] = useState<Loaded | null>(() => last && { ...last, fresh: false });
  const [named, setNamed] = useState<PageSummary | null>(null);
  const [stop, setStop] = useState("");

  useEffect(() => {
    if (!user) return;
    let left = false;
    api<{ documents: PageSummary[] }>("/documents").then(
      ({ documents }) => {
        if (left) return;
        last = { user: user.id, pages: documents.filter((page) => page.current), fresh: last?.user !== user.id };
        setLoaded(last);
      },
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

  if (!session || !user)
    return (
      <div className="library">
        <Loading />
      </div>
    );
  const sheets = shelves.flatMap((shelf) => shelf.sheets);
  // The sheet that Tab goes to: where the arrows were last, or else the first one.
  const tabStop = sheets.some((page) => page.id === stop) ? stop : sheets[0]?.id;
  const marked = (page: PageSummary) => cited.has(page.id) || read.has(page.id);

  return (
    <section className={`library${loaded?.fresh ? " dealing" : ""}`} aria-label="The library">
      <header>
        <h2>
          {user.name} can open {reach(user.groups, session.library)}
        </h2>
        <p className="note">
          {named ? named.title : "The database hides the rest, so the agent never sees them either."}
        </p>
      </header>
      <ul className="counts">
        {shelves.map((shelf) => {
          const quotes = shelf.sheets.filter((page) => cited.has(page.id)).length;
          return (
            <li key={shelf.name} className={shelf.open ? undefined : "locked"}>
              {shelf.open ? (
                <Link href={`/pages?group=${shelf.name}`}>{groupName(shelf.name)}</Link>
              ) : (
                <span>
                  {groupName(shelf.name)}
                  <LockIcon />
                </span>
              )}
              <span>
                {quotes > 0 && <b>{quotes} quoted, </b>}
                {plural(shelf.pages, "page")}
              </span>
            </li>
          );
        })}
      </ul>
      <div
        className="shelves"
        role="group"
        aria-label="Pages. The arrow keys move between them."
        onKeyDown={(event) => {
          const to = neighbour([...event.currentTarget.querySelectorAll<HTMLElement>("button.sheet")], event.key);
          if (!to) return;
          event.preventDefault();
          to.focus();
        }}
      >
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
                      data-page={page.id}
                      style={{ "--n": n } as React.CSSProperties}
                      aria-label={page.title}
                      tabIndex={page.id === tabStop ? 0 : -1}
                      onClick={() => onOpen(page)}
                      onPointerEnter={(event) => event.pointerType === "mouse" && setNamed(page)}
                      onPointerLeave={() => setNamed(null)}
                      onFocus={() => {
                        setNamed(page);
                        setStop(page.id);
                      }}
                      onBlur={() => setNamed(null)}
                    />
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      </div>
      {sheets.some(marked) && (
        <p className="legend note">
          <span className="sheet read" aria-hidden="true" /> read for this question
          <span className="sheet cited" aria-hidden="true" /> quoted in the answer
        </p>
      )}
    </section>
  );
}
