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
  const marks = useMemo(() => marksFor(page, quotes), [page, quotes]);

  useEffect(() => {
    const first = frame.current?.querySelector("mark.ink");
    // Some test environments have no scrollIntoView.
    first?.scrollIntoView?.({ block: "center", behavior: "smooth" });
  }, [marks]);

  return (
    <article className="reader" ref={frame}>
      <header>
        <h2>{page.title}</h2>
        <p className="note">
          In force {page.effective_to ? `${day(page.effective_from)} to ${day(page.effective_to)}` : `since ${day(page.effective_from)}`}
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
        {page.effective_to && <p className="notice warn">This version has been replaced by a newer one.</p>}
      </header>
      <PageText body={page.body} marks={marks} />
    </article>
  );
}
