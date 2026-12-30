"use client";

import { useEffect, useMemo, useRef } from "react";
import { day, groupName } from "../lib/format";
import { locate, type Range } from "../lib/markdown";
import type { Citation, HandbookPage } from "../lib/types";
import { PageText } from "./PageText";

/** Where each quote sits in the page. A citation counts from its passage, so the passage's place is added. */
export function marksFor(page: HandbookPage, quotes: Pick<Citation, "chunk_id" | "quote" | "start">[]): Range[] {
  return quotes.flatMap((quote) => {
    const passage = page.passages.find((item) => item.id === quote.chunk_id);
    const place = locate(page.body, quote.quote, passage?.start_char ?? 0);
    return place ? [place] : [];
  });
}

const NO_QUOTES: Citation[] = [];

export function Reader({ page, quotes = NO_QUOTES }: { page: HandbookPage; quotes?: Citation[] }) {
  const frame = useRef<HTMLDivElement>(null);
  const shown = useRef("");
  const marks = useMemo(() => marksFor(page, quotes), [page, quotes]);

  useEffect(() => {
    // A page that has just opened starts at the quote. Smooth scrolling is for moving between two quotes of one page.
    const behavior = shown.current === page.id ? "smooth" : "instant";
    shown.current = page.id;
    // Some test environments have no scrollIntoView.
    frame.current?.querySelector("mark.ink")?.scrollIntoView?.({ block: "center", behavior });
  }, [marks, page.id]);

  return (
    <article className="reader" ref={frame}>
      <header>
        <h2>{page.title}</h2>
        <p className="note">
          In force from {day(page.effective_from)}
          {page.effective_to && ` to ${day(page.effective_to)}`}
          {" · "}
          {page.groups.map(groupName).join(", ")}
          {page.url && (
            <>
              {" · "}
              <a href={page.url} target="_blank" rel="noopener noreferrer">
                Original
              </a>
            </>
          )}
        </p>
        {!page.current && (
          <p className="notice warn">
            {page.effective_to ? "This version has been replaced by a newer one." : "This version is not in force yet."}
          </p>
        )}
      </header>
      <PageText body={page.body} marks={marks} />
    </article>
  );
}
