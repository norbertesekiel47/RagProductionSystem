"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { BackIcon } from "../../components/icons";
import { Reader } from "../../components/Reader";
import { pagePath } from "../../lib/api";
import { day } from "../../lib/format";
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
      {page && <Reader page={page} />}
    </div>
  );
}
