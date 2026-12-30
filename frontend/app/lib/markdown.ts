// A small Markdown reader that remembers where every piece of text came from.
//
// An answer cites character positions in the page. Ordinary renderers throw positions away, so this one
// keeps them: `span.text` is always exactly `source.slice(span.start, span.start + span.text.length)`.

export interface Span {
  text: string;
  start: number;
  strong?: boolean;
  em?: boolean;
  code?: boolean;
  href?: string;
}

export type Block =
  | { type: "heading"; level: number; start: number; end: number; spans: Span[] }
  | { type: "paragraph" | "quote"; start: number; end: number; spans: Span[] }
  | { type: "item"; depth: number; marker: string; start: number; end: number; spans: Span[] }
  | { type: "table"; start: number; end: number; header: Span[][]; rows: Span[][][] }
  | { type: "code"; start: number; end: number; spans: Span[] }
  | { type: "rule"; start: number; end: number };

const HEADING = /^(#{1,6})\s+(.*?)\s*#*\s*$/;
const ITEM = /^(\s*)([-*+]|\d+[.)])\s+/;
const FENCE = /^\s*(```|~~~)/;
const RULE = /^\s*([-*_])(\s*\1){2,}\s*$/;
const TABLE_RULE = /^[\s|:-]+$/;
/** "[name]: address", which gives a link its address and is not text to read. */
const DEFINITION = /^\s{0,3}\[([^\]]+)\]:\s+(\S+)/;

/** "{.name #id}" after a heading or on a line of its own: how the page is styled, which is not text to read. */
const ATTRIBUTES = /\s*\{(?:\s*(?:[.#][\w-]+|[\w-]+="[^"{}]*"))+\s*\}$/;

/** The address behind each link name on a page. */
type Links = ReadonlyMap<string, string>;
const NO_LINKS: Links = new Map();

const INLINE =
  /`([^`\n]+)`|\*\*([^\n]+?)\*\*|(?<!\w)__(?=\S)([^\n]+?)(?<=\S)__(?!\w)|\*([^*\n]+?)\*|(?<![\w])_([^_\n]+?)_(?![\w])|\[([^\]\n]*)\]\(([^)\s]+)[^)]*\)|\[([^\]\n]+)\](?:\[([^\]\n]*)\])?|(https?:\/\/[^\s<>)|]+[^\s<>)|.,;:!?'"])/g;

type Style = Pick<Span, "strong" | "em" | "code" | "href">;

/** Only web links are followed. Page text is somebody's data, so it never gets to pick another scheme. */
function safeLink(target: string): string | undefined {
  if (/^https?:\/\//i.test(target)) return target;
  if (target.startsWith("/") && !target.startsWith("//")) return `https://handbook.gitlab.com${target}`;
  return undefined;
}

export function inline(text: string, start: number, links = NO_LINKS, style: Style = {}): Span[] {
  const spans: Span[] = [];
  const push = (from: number, to: number) => {
    if (to > from) spans.push({ ...style, text: text.slice(from, to), start: start + from });
  };
  let last = 0;
  const pattern = new RegExp(INLINE);
  for (let match = pattern.exec(text); match; match = pattern.exec(text)) {
    const at = match.index;
    const [whole, code, strong, strong2, em, em2, label, target, named, name, url] = match;
    const address = named === undefined ? target : links.get((name || named).toLowerCase());
    if (named !== undefined && address === undefined) {
      pattern.lastIndex = at + 1; // ordinary brackets
      continue;
    }
    push(last, at);
    last = at + whole.length;
    if (code !== undefined) spans.push({ ...style, code: true, text: code, start: start + at + 1 });
    else if (strong !== undefined || strong2 !== undefined)
      spans.push(...inline(strong ?? strong2, start + at + 2, links, { ...style, strong: true }));
    else if (em !== undefined || em2 !== undefined)
      spans.push(...inline(em ?? em2, start + at + 1, links, { ...style, em: true }));
    else if (url !== undefined) spans.push({ ...style, href: url, text: url, start: start + at });
    else spans.push(...inline(label ?? named, start + at + 1, links, { ...style, href: safeLink(address ?? "") }));
  }
  push(last, text.length);
  return spans;
}

function cells(line: string, start: number, links: Links): Span[][] {
  const found: Span[][] = [];
  let from = line.indexOf("|") + 1;
  for (let at = from; at <= line.length; at += 1) {
    const end = at === line.length;
    if (!end && (line[at] !== "|" || line[at - 1] === "\\")) continue;
    const raw = line.slice(from, at);
    if (end && !raw.trim()) break;
    const lead = raw.length - raw.trimStart().length;
    found.push(inline(raw.trim(), start + from + lead, links));
    from = at + 1;
  }
  return found;
}

export function parsePage(source: string): Block[] {
  const blocks: Block[] = [];
  const lines: { text: string; start: number }[] = [];
  let offset = 0;
  for (const text of source.split("\n")) {
    lines.push({ text: text.trimEnd(), start: offset });
    offset += text.length + 1;
  }
  const links = new Map(
    lines.flatMap(({ text }) => {
      const [, name, address] = DEFINITION.exec(text) ?? [];
      return name ? [[name.toLowerCase(), address] as const] : [];
    }),
  );
  // The number each list has reached, by depth. A source may write "1." for every item and leave the counting to us.
  let counts: (number | undefined)[] = [];
  let open = false; // true while the last block is a paragraph, quote or item that can take one more line

  for (let n = 0; n < lines.length; n += 1) {
    const { text, start } = lines[n];
    const end = start + text.length;
    if (FENCE.test(text)) {
      const first = n + 1;
      do n += 1;
      while (n < lines.length && !FENCE.test(lines[n].text));
      const from = lines[first]?.start ?? end;
      const to = n < lines.length ? Math.max(from, lines[n].start - 1) : source.length;
      blocks.push({ type: "code", start, end: to, spans: [{ text: source.slice(from, to), start: from, code: true }] });
      open = false;
      continue;
    }
    if (DEFINITION.test(text) || !text.replace(ATTRIBUTES, "").trim()) {
      open = false;
      continue;
    }
    const heading = HEADING.exec(text);
    if (heading) {
      counts = [];
      const at = start + text.indexOf(heading[2], heading[1].length);
      const spans = inline(heading[2].replace(ATTRIBUTES, ""), at, links);
      blocks.push({ type: "heading", level: heading[1].length, start, end, spans });
      open = false;
    } else if (RULE.test(text)) {
      blocks.push({ type: "rule", start, end });
      open = false;
    } else if (text.trimStart().startsWith("|")) {
      const rows: { text: string; start: number }[] = [];
      for (; n < lines.length && lines[n].text.trimStart().startsWith("|"); n += 1) rows.push(lines[n]);
      n -= 1;
      const ruled = rows.length > 1 && TABLE_RULE.test(rows[1].text);
      const last = rows[rows.length - 1];
      blocks.push({
        type: "table",
        start,
        end: last.start + last.text.length,
        header: ruled ? cells(rows[0].text, rows[0].start, links) : [],
        rows: rows.slice(ruled ? 2 : 0).map((row) => cells(row.text, row.start, links)),
      });
      open = false;
    } else {
      const item = ITEM.exec(text);
      const previous = blocks[blocks.length - 1];
      if (item) {
        const at = item[0].length;
        const depth = Math.min(3, Math.floor(item[1].length / 2));
        const before = counts[depth];
        const number = /\d/.test(item[2]) ? (before === undefined ? parseInt(item[2], 10) : before + 1) : undefined;
        counts = [...Array.from({ length: depth }, (_, n) => counts[n]), number];
        blocks.push({
          type: "item",
          depth,
          marker: number === undefined ? item[2] : `${number}.`,
          start,
          end,
          spans: inline(text.slice(at), start + at, links),
        });
      } else if (open && previous && "spans" in previous) {
        const lead = text.length - text.trimStart().length;
        previous.spans.push({ text: "\n", start: start - 1 }, ...inline(text.trimStart(), start + lead, links));
        previous.end = end;
      } else {
        if (!/^\s/.test(text)) counts = []; // text at the margin ends every list
        const quote = /^\s*>\s?/.exec(text);
        const lead = quote ? quote[0].length : text.length - text.trimStart().length;
        blocks.push({
          type: quote ? "quote" : "paragraph",
          start,
          end,
          spans: inline(text.slice(lead), start + lead, links),
        });
      }
      open = true;
    }
  }
  return blocks;
}

export interface Range {
  start: number;
  end: number;
}

/** Where a quote sits in the page. `from` is where its passage starts. A repeated table header sits before it. */
export function locate(body: string, quote: string, from: number): Range | null {
  const later = body.indexOf(quote, Math.max(0, from));
  const at = later >= 0 ? later : body.indexOf(quote);
  return quote && at >= 0 ? { start: at, end: at + quote.length } : null;
}

/** Cut a span where highlights begin and end. */
export function pieces(span: Span, marks: Range[]): { text: string; marked: boolean }[] {
  const edges = new Set([0, span.text.length]);
  for (const mark of marks) {
    for (const edge of [mark.start - span.start, mark.end - span.start]) {
      if (edge > 0 && edge < span.text.length) edges.add(edge);
    }
  }
  const sorted = [...edges].sort((a, b) => a - b);
  return sorted.slice(1).map((to, n) => {
    const at = span.start + sorted[n];
    return { text: span.text.slice(sorted[n], to), marked: marks.some((mark) => at >= mark.start && at < mark.end) };
  });
}
