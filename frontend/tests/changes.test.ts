import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { changesBetween, diffWords, unitsOf, type Piece } from "../app/components/changes/diff";

const side = (pieces: Piece[], leave: Piece["kind"]) =>
  pieces
    .filter((piece) => piece.kind !== leave)
    .map((piece) => piece.text)
    .join("")
    .replace(/\s+/g, " ")
    .trim();

describe("what changed between two versions", () => {
  it("marks the words that went and the words that came", () => {
    expect(diffWords("Reply within two working days.", "Reply within three calendar days.")).toEqual([
      { kind: "same", text: "Reply within " },
      { kind: "gone", text: "two working" },
      { kind: "new", text: "three calendar" },
      { kind: "same", text: " days." },
    ]);
  });

  it("leaves a word alone when only the mark after it changed", () => {
    expect(diffWords("Meet the targets.", "Meet the targets (monthly).")).toEqual([
      { kind: "same", text: "Meet the targets" },
      { kind: "new", text: " (monthly)" },
      { kind: "same", text: "." },
    ]);
    expect(diffWords("Up to 1,500.", "Up to 1,000.")[1]).toEqual({ kind: "gone", text: "1,500" });
    expect(diffWords("Pay it : now", "Pay it: now").every((piece) => piece.kind === "same")).toBe(true);
  });

  it("reports as few changes as possible, for every pair of short pages", () => {
    const pages: string[][] = [[]];
    for (const page of pages) if (page.length < 4) pages.push(...["ask", "pay", "leave"].map((block) => [...page, block]));
    const longest = (a: string[], b: string[]): number => {
      if (!a.length || !b.length) return 0;
      if (a[0] === b[0]) return 1 + longest(a.slice(1), b.slice(1));
      return Math.max(longest(a.slice(1), b), longest(a, b.slice(1)));
    };
    for (const before of pages)
      for (const after of pages) {
        const changes = changesBetween(before.join("\n\n"), after.join("\n\n")).flatMap((section) => section.changes);
        const fewest = before.length + after.length - 2 * longest(before, after);
        if (changes.length !== fewest) throw new Error(`${before} to ${after}: ${changes.length} changes, not ${fewest}`);
      }
  });

  it("does not list the addresses of links", () => {
    expect(changesBetween("Text.\n\n[a]: https://a.example\n", "Text.\n\n[a]: https://b.example\n")).toEqual([]);
  });

  it("puts each change under its heading, and leaves out what stayed", () => {
    const before = "# Leave\n\nAsk your manager.\n\n## Length\n\n- You get 16 weeks.\n- Tell us early.\n";
    const after = "# Leave\n\nAsk your manager.\n\n## Length\n\n- You get 18 weeks.\n\n## Pay\n\nPay is full.\n";
    expect(changesBetween(before, after)).toEqual([
      {
        heading: "Length",
        changes: [
          [
            { kind: "same", text: "You get " },
            { kind: "gone", text: "16" },
            { kind: "new", text: "18" },
            { kind: "same", text: " weeks." },
          ],
          [{ kind: "gone", text: "Tell us early." }],
        ],
      },
      { heading: "Pay", changes: [[{ kind: "new", text: "Pay is full." }]] },
    ]);
  });

  it("shows a block as edited when two words in five stayed, and as swapped when fewer did", () => {
    const kinds = (before: string, after: string) =>
      changesBetween(before, after)[0].changes.map((change) => change.map((piece) => piece.kind));
    expect(kinds("one two three four five", "one two six seven eight")).toEqual([["same", "gone", "new"]]);
    expect(kinds("one two three four five", "one six seven eight nine")).toEqual([["gone"], ["new"]]);
  });

  it("compares a table row by row", () => {
    const table = (limit: string) => `| Role | Limit |\n|---|---|\n| VP | $5,000 |\n| Director | ${limit} |\n`;
    expect(changesBetween(table("$500"), table("$900"))[0].changes).toEqual([
      [
        { kind: "same", text: "Director · " },
        { kind: "gone", text: "$500" },
        { kind: "new", text: "$900" },
      ],
    ]);
  });

  it("finds nothing in two equal pages", () => {
    expect(changesBetween("# A\n\nText.\n", "# A\n\nText.\n")).toEqual([]);
    expect(changesBetween("Two\nlines.\n", "Two lines.\n")).toEqual([]);
  });

  it("loses no words on any real page with two versions", () => {
    const corpus = `${process.cwd()}/../corpus`;
    const pages = JSON.parse(readFileSync(`${corpus}/manifest.json`, "utf8")) as Record<string, string>[];
    const text = (file: string) => readFileSync(`${corpus}/pages/${file}`, "utf8");
    const pairs = pages.flatMap((page) =>
      pages.filter((other) => other.source === page.source && other.effective > page.effective).map((other) => [page, other]),
    );
    expect(pairs.length).toBeGreaterThanOrEqual(16);
    for (const [older, newer] of pairs) {
      const blocks = (file: string) => new Set(unitsOf(text(file)).map((unit) => unit.text.replace(/\s+/g, " ").trim()));
      const [before, after] = [blocks(older.file), blocks(newer.file)];
      const changes = changesBetween(text(older.file), text(newer.file)).flatMap((section) => section.changes);
      const old = new Set(changes.map((change) => side(change, "new")).filter(Boolean));
      const now = new Set(changes.map((change) => side(change, "gone")).filter(Boolean));
      // Each side of a change is a whole block of that version, and no changed block is left out.
      expect(old.difference(before)).toEqual(new Set());
      expect(now.difference(after)).toEqual(new Set());
      expect(before.difference(after).difference(old)).toEqual(new Set());
      expect(after.difference(before).difference(now)).toEqual(new Set());
    }
  });
});
