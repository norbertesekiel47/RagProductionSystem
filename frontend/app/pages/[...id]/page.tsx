"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useMemo, useState } from "react";
import { Changes } from "../../components/changes/Changes";
import { BackIcon } from "../../components/icons";
import { sectionId } from "../../components/PageText";
import { Reader } from "../../components/Reader";
import { RemovePage } from "../../components/RemovePage";
import { Loading, Problem } from "../../components/Waiting";
import { pagePath } from "../../lib/api";
import { day } from "../../lib/format";
import { parsePage } from "../../lib/markdown";
import { useSession } from "../../lib/session";
import type { HandbookPage } from "../../lib/types";
import { useApi } from "../../lib/useApi";
import { useStartAtTop } from "../../lib/useStartAtTop";
import { useTitle } from "../../lib/useTitle";

export default function PagePage() {
  const { id } = useParams<{ id: string[] }>();
  const { session } = useSession();
  const documentId = id.map(decodeURIComponent).join("/");
  useStartAtTop(documentId);
  const { data: page, problem, missing, loading, reload } = useApi<HandbookPage>(`/documents/${pagePath(documentId)}`);
  useTitle(missing ? "Not found" : page?.title);
  const headings = useMemo(() => (page ? headingsOf(page.body) : []), [page]);
  const [comparing, setComparing] = useState(false);

  return (
    <div className="screen reading">
      <Link className="back" href="/pages">
        <BackIcon />
        All pages
      </Link>
      {loading && <Loading />}
      {problem && <Problem text={problem} onRetry={missing ? undefined : reload} />}
      {page && page.versions.length > 1 && (
        <nav className="choices" aria-label="Versions of this page">
          {[...page.versions].reverse().map((version) => (
            <Link
              key={version.id}
              className="button"
              href={`/pages/${pagePath(version.id)}`}
              aria-current={version.id === page.id && !comparing ? "page" : undefined}
              onClick={() => setComparing(false)}
            >
              {day(version.effective_from)}
              {version.current && <span className="tag">In force</span>}
            </Link>
          ))}
          <button type="button" aria-pressed={comparing} onClick={() => setComparing(!comparing)}>
            What changed
          </button>
        </nav>
      )}
      {page && comparing && <Changes page={page} />}
      {page && !comparing && (
        <div className="reading-body">
          {headings.length > 0 && (
            <details className="outline-fold">
              <summary>On this page</summary>
              <Outline headings={headings} />
            </details>
          )}
          <Reader page={page} />
          {headings.length > 0 && (
            <nav className="outline" aria-labelledby="outline-title">
              <h2 id="outline-title">On this page</h2>
              <Outline headings={headings} />
            </nav>
          )}
        </div>
      )}
      {page && session?.user?.is_admin && !session.public && <RemovePage key={page.id} page={page} />}
    </div>
  );
}

interface Heading {
  start: number;
  level: number;
  text: string;
}

/** The headings to list. A short page needs no list. */
function headingsOf(body: string): Heading[] {
  const found = parsePage(body).flatMap((block) =>
    block.type === "heading" && block.level <= 3
      ? [{ start: block.start, level: block.level, text: block.spans.map((span) => span.text).join("") }]
      : [],
  );
  return found.length < 3 ? [] : found;
}

function Outline({ headings }: { headings: Heading[] }) {
  return (
    <ol>
      {headings.map(({ start, level, text }) => (
        <li key={start} data-level={level}>
          <a href={`#${sectionId(start)}`}>{text}</a>
        </li>
      ))}
    </ol>
  );
}
