import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { inline, locate, parsePage, pieces, type Block, type Span } from "@/app/lib/markdown";

function spansOf(block: Block): Span[] {
  if (block.type === "rule") return [];
  if (block.type === "table") return [...block.header.flat(), ...block.rows.flat(2)];
  return block.spans;
}

describe("parsePage", () => {
  const folder = path.resolve(__dirname, "../../corpus/pages");
  const files = readdirSync(folder).filter((name) => name.endsWith(".md"));

  it("keeps the place of every piece of text, on every page of the handbook", () => {
    expect(files.length).toBeGreaterThan(60);
    for (const file of files) {
      const source = readFileSync(path.join(folder, file), "utf8");
      for (const block of parsePage(source))
        for (const span of spansOf(block)) {
          const end = span.start + span.text.length;
          const there = source.slice(span.start, end);
          if (there !== span.text) throw new Error(`${file} at ${span.start}: ${span.text} is not ${there}`);
          if (span.start < block.start || end > block.end) throw new Error(`${file} at ${span.start}: outside its block`);
        }
    }
  });

  it("loses no word of a page", () => {
    // Link targets, table rules and markers are not text a reader sees.
    const source = readFileSync(path.join(folder, files.find((name) => name.includes("error-budgets")) ?? ""), "utf8");
    const seen = parsePage(source).flatMap(spansOf).map((span) => span.text).join(" ");
    const plain = source.replace(/\]\([^)]*\)/g, " ").replace(/^\[[^\]]+\]: .*$/gm, " ").replace(/[^A-Za-z]+/g, " ");
    const missing = plain.split(" ").filter((word) => word.length > 4 && !seen.includes(word));
    expect(missing).toEqual([]);
  });

  it("reads headings, lists, tables, code and quotes", () => {
    const blocks = parsePage(
      "## Pay\n\nOne line\nand more\n\n- first\n  - second\n\n| A | B |\n| - | - |\n| 1 | 2 |\n\n```\n# not a heading\n```\n\n> said\n\n---\n",
    );
    expect(blocks.map((block) => block.type)).toEqual([
      "heading",
      "paragraph",
      "item",
      "item",
      "table",
      "code",
      "quote",
      "rule",
    ]);
    const table = blocks[4];
    expect(table.type === "table" && table.rows[0].map((cell) => cell[0].text)).toEqual(["1", "2"]);
  });

  it("counts a numbered list, also when the source writes the same number each time", () => {
    const numbers = (source: string) =>
      parsePage(source).flatMap((block) => (block.type === "item" ? [`${block.depth} ${block.marker}`] : []));
    expect(numbers("1. a\n1. b\n   - c\n1. d\n\n   more on d\n\n1. e\n")).toEqual(["0 1.", "0 2.", "1 -", "0 3.", "0 4."]);
    expect(numbers("3. a\n4. b\n\nText.\n\n1. c\n")).toEqual(["0 3.", "0 4.", "0 1."]);
    expect(numbers("1. a\n   1. b\n   1. c\n1. d\n   1. e\n")).toEqual(["0 1.", "1 1.", "1 2.", "0 2.", "1 1."]);
    expect(numbers("1. a\n- b\n1. c\n")).toEqual(["0 1.", "0 -", "0 1."]);
  });

  it("leaves out how the source page was styled, and nothing else in braces", () => {
    const source =
      '### RED{.text-danger #red}\n\n{style="color: #8B0000" #regulated}\n\nSay {{JOB_TITLE}} and {x}.\n\n{{START_DATE}}\n';
    const blocks = parsePage(source).map((block) => spansOf(block).map((span) => span.text).join(""));
    expect(blocks).toEqual(["RED", "Say {{JOB_TITLE}} and {x}.", "{{START_DATE}}"]);
  });

  it("reads named links, and leaves their addresses out of the text", () => {
    const source = "See the [SLA board] or [this one][sla board], not [x] or [a note].\n\n[SLA board]: https://example.com/d?x=1\n[a]: b\n";
    const spans = parsePage(source).flatMap(spansOf);
    expect(spans.map((span) => span.text).join("")).toBe("See the SLA board or this one, not [x] or [a note].");
    expect(spans.filter((span) => span.href).map((span) => [span.text, span.href])).toEqual([
      ["SLA board", "https://example.com/d?x=1"],
      ["this one", "https://example.com/d?x=1"],
    ]);
    for (const span of spans) expect(source.slice(span.start, span.start + span.text.length)).toBe(span.text);
  });

  it("joins a second line to its paragraph or list item, and to nothing else", () => {
    const read = (source: string) =>
      parsePage(source).map((block) => [block.type, spansOf(block).map((span) => span.text).join("")]);
    expect(read("- first\n  and more\n")).toEqual([["item", "first\nand more"]]);
    expect(read("```\ncode\n```\nText after\n")).toEqual([
      ["code", "code"],
      ["paragraph", "Text after"],
    ]);
    expect(read("# Pay\nText after\n")).toEqual([
      ["heading", "Pay"],
      ["paragraph", "Text after"],
    ]);
  });

  it("keeps every cell of a table, with or without a header, up to the last character of the page", () => {
    const read = (source: string) =>
      parsePage(source).map((block) =>
        block.type === "table"
          ? [block.header, block.rows.flat()].map((row) => row.map((cell) => cell.map((span) => span.text).join("")))
          : spansOf(block).map((span) => span.text).join(""),
      );
    expect(read("| A | B | C |\n|---|---|---|\n| 1 |  | a \\| b |\nText after\n")).toEqual([
      [["A", "B", "C"], ["1", "", "a \\| b"]],
      "Text after",
    ]);
    expect(read("| 1 | 2 |\n| 3 | 4 |")).toEqual([[[], ["1", "2", "3", "4"]]]);
    expect(read("| 1 | 2\n")).toEqual([[[], ["1", "2"]]]);
  });

  it("sets list items in by how far they are indented, three levels at most", () => {
    const depths = parsePage("- a\n  - b\n    1. c\n          - d\n").map((block) => block.type === "item" && block.depth);
    expect(depths).toEqual([0, 1, 2, 3]);
    expect(parsePage("### Pay\n\n2. second\n")).toMatchObject([{ level: 3 }, { marker: "2." }]);
  });

  it("survives a code block that never ends", () => {
    const [block] = parsePage("```\nlast words");
    expect(block.type === "code" && block.spans[0]).toEqual({ text: "last words", start: 4, code: true });
  });
});

describe("inline", () => {
  it("marks up bold, italics, code and links, one inside the other", () => {
    const spans = inline("**see [the page](/handbook/x)** and `run` it", 10);
    expect(spans.map((span) => span.text)).toEqual(["see ", "the page", " and ", "run", " it"]);
    expect(spans[1]).toMatchObject({ strong: true, href: "https://handbook.gitlab.com/handbook/x", start: 17 });
  });

  it("reads underscores as it reads stars, but not inside a word", () => {
    expect(inline("__now__ or _later_, not snake_case_name", 0)).toEqual([
      { text: "now", start: 2, strong: true },
      { text: " or ", start: 7 },
      { text: "later", start: 12, em: true },
      { text: ", not snake_case_name", start: 18 },
    ]);
  });

  it("marks what is code, and leaves the signs inside it alone", () => {
    expect(inline("Run `a**b**` now", 5)).toEqual([
      { text: "Run ", start: 5 },
      { text: "a**b**", start: 10, code: true },
      { text: " now", start: 17 },
    ]);
  });

  it("leaves the underscores of code words in the text", () => {
    for (const text of ["window.__x=2; window.__y=3", "call __init__.py and a__b__c", "a __ b __ c"])
      expect(inline(text, 0).filter((span) => span.text !== "init").map((span) => span.text).join("")).toContain("__");
    expect(inline("window.__x=2; window.__y=3", 0)).toEqual([{ text: "window.__x=2; window.__y=3", start: 0 }]);
  });

  it("never links anywhere but the web", () => {
    for (const target of ["javascript:alert(1)", "data:text/html,x", "//evil.example", "file:///etc/passwd"]) {
      expect(inline(`[go](${target})`, 0)[0].href).toBeUndefined();
    }
  });
});

describe("highlighting", () => {
  it("cuts a span exactly where the quote starts and ends", () => {
    const parts = pieces({ text: "wait 30 days first", start: 100 }, [{ start: 105, end: 112 }]);
    expect(parts).toEqual([
      { text: "wait ", marked: false },
      { text: "30 days", marked: true },
      { text: " first", marked: false },
    ]);
  });

  it("can start one letter in and end one letter early", () => {
    const parts = pieces({ text: "(30)", start: 100 }, [{ start: 101, end: 103 }]);
    expect(parts.map((part) => part.text)).toEqual(["(", "30", ")"]);
  });

  it("stays inside the span when a quote runs on past it", () => {
    expect(pieces({ text: "30 days", start: 100 }, [{ start: 90, end: 140 }])).toEqual([{ text: "30 days", marked: true }]);
  });

  it("finds a quote after its passage starts, not an earlier copy of the same words", () => {
    const body = "Wait 5 days. Later on: Wait 5 days.";
    expect(locate(body, "Wait 5 days", 12)).toEqual({ start: 23, end: 34 });
    expect(locate(body, "Wait 5 days", 0)?.start).toBe(0);
  });

  it("finds a table header that sits before its passage, and nothing when the words aren't there", () => {
    expect(locate("| Fee |\n| 5 |", "| Fee |", 8)?.start).toBe(0);
    expect(locate("abc", "xyz", 0)).toBeNull();
    expect(locate("abc", "", 0)).toBeNull();
  });
});
