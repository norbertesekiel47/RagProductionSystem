"use client";

import { useMemo } from "react";
import { pagePath } from "../../lib/api";
import { day } from "../../lib/format";
import type { HandbookPage } from "../../lib/types";
import { useApi } from "../../lib/useApi";
import { changesBetween, type Piece } from "./diff";
import "./changes.css";

/** Spaces stay outside the mark, so that a highlight ends where its last word does. */
function Words({ piece, next }: { piece: Piece; next?: Piece }) {
  const Tag = piece.kind === "gone" ? "del" : "ins";
  const text = piece.text.trim();
  if (piece.kind === "same" || !text) return piece.text;
  return (
    <>
      {/^\s/.test(piece.text) && " "}
      <Tag>{text}</Tag>
      {(/\s$/.test(piece.text) || (piece.kind === "gone" && next?.kind === "new")) && " "}
    </>
  );
}

/** The version to compare with: the one before this one, or the next one when this is the oldest. */
function neighbour(page: HandbookPage) {
  const inOrder = [...page.versions].sort((a, b) => a.effective_from.localeCompare(b.effective_from));
  const at = inOrder.findIndex((version) => version.id === page.id);
  return inOrder[at === 0 ? 1 : at - 1];
}

/** What changed between this version of a page and its neighbour. Needs only pages this person can open. */
export function Changes({ page }: { page: HandbookPage }) {
  const { data: other, problem } = useApi<HandbookPage>(`/documents/${pagePath(neighbour(page).id)}`);
  const [before, after] = other && other.effective_from > page.effective_from ? [page, other] : [other, page];
  const sections = useMemo(() => (before ? changesBetween(before.body, after.body) : []), [before, after]);

  if (problem) return <p className="notice bad">{problem}</p>;
  if (!before) return <p className="note">Comparing…</p>;
  const all = sections.flatMap((section) => section.changes);
  const only = (kind: Piece["kind"]) => all.filter((change) => change.every((piece) => piece.kind === kind)).length;
  const [added, removed] = [only("new"), only("gone")];

  return (
    <article className="changes">
      <header>
        <h1>{page.title}</h1>
        <p className="note">
          From {day(before.effective_from)} to {day(after.effective_from)}: {all.length - added - removed} edited, {added}{" "}
          added, {removed} removed.
        </p>
      </header>
      {sections.map((section, n) => (
        <section key={n}>
          <h2>{section.heading || page.title}</h2>
          {section.changes.map((change, c) => (
            <p key={c}>
              {change.map((piece, p) => (
                <Words key={p} piece={piece} next={change[p + 1]} />
              ))}
            </p>
          ))}
        </section>
      ))}
      {!sections.length && <p>The words are the same in both versions.</p>}
    </article>
  );
}
