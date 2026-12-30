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
      for (const span of parsePage(source).flatMap(spansOf)) {
        const there = source.slice(span.start, span.start + span.text.length);
        if (there !== span.text) throw new Error(`${file} at ${span.start}: ${span.text} is not ${there}`);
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

  it("survives a code block that never ends", () => {
    const [block] = parsePage("```\nlast words");
    expect(block.type === "code" && block.spans[0].text).toBe("last words");
  });
});

describe("inline", () => {
  it("marks up bold, italics, code and links, one inside the other", () => {
    const spans = inline("**see [the page](/handbook/x)** and `run` it", 10);
    expect(spans.map((span) => span.text)).toEqual(["see ", "the page", " and ", "run", " it"]);
    expect(spans[1]).toMatchObject({ strong: true, href: "https://handbook.gitlab.com/handbook/x", start: 17 });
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

  it("finds a quote after its passage starts, not an earlier copy of the same words", () => {
    const body = "Wait 5 days. Later on: Wait 5 days.";
    expect(locate(body, "Wait 5 days", 12)?.start).toBe(23);
    expect(locate(body, "Wait 5 days", 0)?.start).toBe(0);
  });

  it("finds a table header that sits before its passage, and nothing when the words aren't there", () => {
    expect(locate("| Fee |\n| 5 |", "| Fee |", 8)?.start).toBe(0);
    expect(locate("abc", "xyz", 0)).toBeNull();
    expect(locate("abc", "", 0)).toBeNull();
  });
});
