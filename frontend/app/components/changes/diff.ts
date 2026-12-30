// What changed between two versions of a page, block by block and then word by word.

import { parsePage, type Span } from "../../lib/markdown";

export interface Piece {
  text: string;
  kind: "same" | "gone" | "new";
}
export interface Section {
  heading: string;
  changes: Piece[][];
}

interface Unit {
  heading: string;
  text: string;
  /** The text with every space and line break written the same way. */
  flat: string;
}

/** Two blocks are one edited block, not one removed and one added, when at least this share of their words is the same. */
const SAME_BLOCK = 0.4;

const flat = (text: string) => text.replace(/\s+/g, " ").trim();
const plain = (spans: Span[]) => spans.map((span) => span.text).join("");

/** Paragraphs, list items and table rows, each with the heading above it. */
export function unitsOf(body: string): Unit[] {
  let heading = "";
  return parsePage(body).flatMap((block): Unit[] => {
    if (block.type === "rule") return [];
    if (block.type === "heading") {
      heading = plain(block.spans);
      return [];
    }
    const texts =
      block.type === "table" ? block.rows.map((row) => row.map(plain).filter(Boolean).join(" · ")) : [plain(block.spans)];
    return texts.filter((text) => text.trim()).map((text) => ({ heading, text, flat: flat(text) }));
  });
}

/** The longest list of items that both have, in order, as pairs of positions. */
function common<T>(before: T[], after: T[], same: (a: T, b: T) => boolean): [number, number][] {
  const width = after.length + 1;
  const best = new Uint32Array((before.length + 1) * width);
  for (let a = before.length - 1; a >= 0; a -= 1) {
    for (let b = after.length - 1; b >= 0; b -= 1) {
      best[a * width + b] = same(before[a], after[b])
        ? best[(a + 1) * width + b + 1] + 1
        : Math.max(best[(a + 1) * width + b], best[a * width + b + 1]);
    }
  }
  const pairs: [number, number][] = [];
  for (let a = 0, b = 0; a < before.length && b < after.length; ) {
    if (same(before[a], after[b])) pairs.push([a++, b++]);
    else if (best[(a + 1) * width + b] >= best[a * width + b + 1]) a += 1;
    else b += 1;
  }
  return pairs;
}

/** A word keeps the marks inside it ("don't", "24/7") and those of an amount ("$1,500", "5%"). Others stand alone. */
const wordsOf = (text: string) =>
  text.match(/\s+|[$€£]?[\p{L}\p{N}]+(?:[^\s\p{L}\p{N}]+[\p{L}\p{N}]+)*%?|[^\s\p{L}\p{N}]/gu) ?? [];
const readable = (text: string) => /[\p{L}\p{N}]/u.test(text);
/** A line break and a space are the same thing here: only words count as a change. */
const sameWord = (a: string, b: string) => a === b || !(a.trim() || b.trim());

export function diffWords(before: string, after: string): Piece[] {
  const old = wordsOf(before);
  const now = wordsOf(after);
  const pieces: Piece[] = [];
  const push = (kind: Piece["kind"], words: string[]) => {
    const text = words.join("");
    const last = pieces.at(-1);
    if (!text) return;
    if (last?.kind === kind) last.text += text;
    else pieces.push({ kind, text });
  };
  let a = 0;
  let b = 0;
  for (const [nextA, nextB] of [...common(old, now, sameWord), [old.length, now.length]]) {
    push("gone", old.slice(a, nextA));
    push("new", now.slice(b, nextB));
    push("same", old.slice(nextA, nextA + 1));
    a = nextA + 1;
    b = nextB + 1;
  }
  return joinGaps(pieces);
}

/** "~~two~~ three ~~working~~ calendar" is easier to read as "~~two working~~ three calendar". A lone comma
    that stayed is no reason to stop either. */
function joinGaps(pieces: Piece[]): Piece[] {
  const joined: Piece[] = [];
  for (let n = 0; n < pieces.length; n += 1) {
    if (pieces[n].kind === "same") {
      joined.push(pieces[n]);
      continue;
    }
    let gone = "";
    let added = "";
    for (; n < pieces.length; n += 1) {
      const { kind, text } = pieces[n];
      const gap = kind === "same" && !readable(text) && pieces[n + 1] && pieces[n + 1].kind !== "same";
      if (kind === "same" && !gap) break;
      if (kind !== "new") gone += text;
      if (kind !== "gone") added += text;
    }
    n -= 1;
    // A side that is only a space is kept when the other side says something, or two of its words would meet.
    if (!gone.trim() && !added.trim()) continue;
    if (gone) joined.push({ kind: "gone", text: gone });
    if (added) joined.push({ kind: "new", text: added });
  }
  return joined;
}

function likeness(a: string, b: string): number {
  const words = (text: string) => text.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
  const left = words(a);
  const right = new Set(words(b));
  return (2 * left.filter((word) => right.has(word)).length) / Math.max(1, left.length + right.size);
}

export function changesBetween(before: string, after: string): Section[] {
  const old = unitsOf(before);
  const now = unitsOf(after);
  const sections: Section[] = [];
  const add = (heading: string, change: Piece[]) => {
    const last = sections.at(-1);
    if (last?.heading === heading) last.changes.push(change);
    else sections.push({ heading, changes: [change] });
  };
  let a = 0;
  let b = 0;
  const kept = common(old, now, (x, y) => x.flat === y.flat);
  for (const [nextA, nextB] of [...kept, [old.length, now.length]]) {
    const gone = old.slice(a, nextA);
    const added = now.slice(b, nextB);
    const edited = common(gone, added, (x, y) => likeness(x.text, y.text) >= SAME_BLOCK);
    let g = 0;
    let n = 0;
    for (const [nextG, nextN] of [...edited, [gone.length, added.length]]) {
      for (const unit of gone.slice(g, nextG)) add(unit.heading, [{ kind: "gone", text: unit.text }]);
      for (const unit of added.slice(n, nextN)) add(unit.heading, [{ kind: "new", text: unit.text }]);
      if (nextG < gone.length) add(added[nextN].heading, diffWords(gone[nextG].text, added[nextN].text));
      g = nextG + 1;
      n = nextN + 1;
    }
    a = nextA + 1;
    b = nextB + 1;
  }
  return sections;
}
