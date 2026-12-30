"use client";

import { memo, useMemo } from "react";
import { parsePage, pieces, type Block, type Range, type Span } from "../lib/markdown";

function Text({ spans, marks }: { spans: Span[]; marks: Range[] }) {
  return spans.map((span) => {
    const text = pieces(span, marks).map((piece, n) =>
      piece.marked ? (
        <mark className="ink" key={n}>
          {piece.text}
        </mark>
      ) : (
        piece.text
      ),
    );
    let node: React.ReactNode = text;
    if (span.code) node = <code>{node}</code>;
    if (span.em) node = <em>{node}</em>;
    if (span.strong) node = <strong>{node}</strong>;
    if (span.href)
      node = (
        <a href={span.href} target="_blank" rel="noopener noreferrer nofollow">
          {node}
        </a>
      );
    return <span key={span.start}>{node}</span>;
  });
}

/** Where a heading is, for links to it. */
export const sectionId = (start: number) => `at-${start}`;

function PageBlock({ block, marks }: { block: Block; marks: Range[] }) {
  switch (block.type) {
    case "heading": {
      // The page's own title is the h2 above it, so its sections start at h3.
      const Tag = `h${Math.min(6, block.level + 1)}` as "h3";
      return (
        <Tag id={sectionId(block.start)}>
          <Text spans={block.spans} marks={marks} />
        </Tag>
      );
    }
    case "item":
      return (
        <div className="page-item" data-depth={block.depth}>
          <span className="page-marker" aria-hidden="true">
            {/\d/.test(block.marker) ? block.marker : "•"}
          </span>
          <div>
            <Text spans={block.spans} marks={marks} />
          </div>
        </div>
      );
    case "table":
      return (
        <div className="page-table" tabIndex={0} role="region" aria-label="Table">
          <table>
            {block.header.length > 0 && (
              <thead>
                <tr>
                  {block.header.map((cell, n) => (
                    <th key={n} scope="col">
                      <Text spans={cell} marks={marks} />
                    </th>
                  ))}
                </tr>
              </thead>
            )}
            <tbody>
              {block.rows.map((row, r) => (
                <tr key={r}>
                  {row.map((cell, n) => (
                    <td key={n}>
                      <Text spans={cell} marks={marks} />
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
    case "code":
      return (
        <pre>
          <Text spans={block.spans} marks={marks} />
        </pre>
      );
    case "quote":
      return (
        <blockquote>
          <Text spans={block.spans} marks={marks} />
        </blockquote>
      );
    case "rule":
      return <hr />;
    default:
      return (
        <p>
          <Text spans={block.spans} marks={marks} />
        </p>
      );
  }
}

const NONE: Range[] = [];

/** A handbook page with the quoted words marked, exactly where they sit in the source. */
export const PageText = memo(function PageText({ body, marks }: { body: string; marks: Range[] }) {
  const blocks = useMemo(() => parsePage(body), [body]);
  return (
    <div className="page-text">
      {blocks.map((block) => {
        const here = marks.filter((mark) => mark.start < block.end && mark.end > block.start);
        return <PageBlock key={block.start} block={block} marks={here.length ? here : NONE} />;
      })}
    </div>
  );
});
