"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useMemo } from "react";
import { BackIcon } from "../../components/icons";
import { sectionId } from "../../components/PageText";
import { Reader } from "../../components/Reader";
import { pagePath } from "../../lib/api";
import { day } from "../../lib/format";
import { parsePage } from "../../lib/markdown";
import type { HandbookPage } from "../../lib/types";
import { useApi } from "../../lib/useApi";

export default function PagePage() {
  const { id } = useParams<{ id: string[] }>();
  const documentId = id.map(decodeURIComponent).join("/");
  const { data: page, problem } = useApi<HandbookPage>(`/documents/${pagePath(documentId)}`);

  return (
    <div className="screen reading">
      <Link className="back" href="/pages">
        <BackIcon />
        All pages
      </Link>
      {problem && (
        <p className="notice bad" role="alert">
          {problem}
        </p>
      )}
      {page && page.versions.length > 1 && (
        <nav className="choices" aria-label="Versions of this page">
          {[...page.versions].reverse().map((version) => (
            <Link
              key={version.id}
              className="button"
              href={`/pages/${pagePath(version.id)}`}
              aria-current={version.id === page.id ? "page" : undefined}
            >
              {day(version.effective_from)}
              {version.effective_to === null && <span className="tag">In force</span>}
            </Link>
          ))}
        </nav>
      )}
      {page && (
        <div className="reading-body">
          <Reader page={page} />
          <Outline body={page.body} />
        </div>
      )}
    </div>
  );
}

function Outline({ body }: { body: string }) {
  const headings = useMemo(() => parsePage(body).filter((block) => block.type === "heading" && block.level <= 3), [body]);
  if (headings.length < 3) return null;
  return (
    <nav className="outline" aria-labelledby="outline-title">
      <h2 id="outline-title">On this page</h2>
      <ol>
        {headings.map(
          (block) =>
            block.type === "heading" && (
              <li key={block.start} data-level={block.level}>
                <a href={`#${sectionId(block.start)}`}>{block.spans.map((span) => span.text).join("")}</a>
              </li>
            ),
        )}
      </ol>
    </nav>
  );
}
