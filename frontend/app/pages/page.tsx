"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useMemo, useState } from "react";
import { AddPage } from "../components/AddPage";
import { Loading, Problem } from "../components/Waiting";
import { pagePath } from "../lib/api";
import { day, groupName, plural } from "../lib/format";
import { useSession } from "../lib/session";
import type { PageSummary } from "../lib/types";
import { useApi } from "../lib/useApi";

export default function PagesPage() {
  // The address can name a group to start with, and it is only known in the browser.
  return (
    <Suspense>
      <Pages />
    </Suspense>
  );
}

function Pages() {
  const { session } = useSession();
  const { data, problem, loading, reload } = useApi<{ documents: PageSummary[] }>("/documents");
  const [filter, setFilter] = useState("");
  const [group, setGroup] = useState(useSearchParams().get("group") ?? "");
  const user = session?.user;

  const { shown, older } = useMemo(() => {
    const all = data?.documents ?? [];
    const words = filter.toLowerCase().trim();
    const count = new Map<string, number>();
    for (const page of all) if (!page.current) count.set(page.source, (count.get(page.source) ?? 0) + 1);
    return {
      older: count,
      shown: all.filter(
        (page) =>
          page.current &&
          (!group || page.groups.includes(group)) &&
          (!words || page.title.toLowerCase().includes(words)),
      ),
    };
  }, [data, filter, group]);

  return (
    <div className="screen">
      <header className="screen-head">
        <div>
          <h1>Pages</h1>
          <p>
            {user ? `What ${user.name} can open. ` : ""}
            Pages they can&apos;t open are left out by the database, so they aren&apos;t even counted here.
          </p>
        </div>
      </header>

      {user?.is_admin && !session?.public && <AddPage live={session?.live ?? false} onAdded={reload} />}

      <div className="filters">
        <label>
          <span className="sr-only">Find a page by title</span>
          <input
            type="search"
            placeholder="Find a page by title"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
          />
        </label>
        <div className="choices" role="group" aria-label="Group">
          {["", ...(user?.groups ?? [])].map((name) => (
            <button key={name} type="button" aria-pressed={group === name} onClick={() => setGroup(name)}>
              {name ? groupName(name) : "All"}
            </button>
          ))}
        </div>
      </div>

      {loading && <Loading />}
      {problem && <Problem text={problem} onRetry={reload} />}
      {data && shown.length === 0 && <p className="nothing">No page matches. Try fewer words or another group.</p>}
      {shown.length > 0 && (
        <table className="page-list">
          <thead>
            <tr>
              <th scope="col">Page</th>
              <th scope="col">Who can open it</th>
              <th scope="col">In force since</th>
              <th scope="col">Older versions</th>
              <th scope="col" className="num">
                Passages
              </th>
            </tr>
          </thead>
          <tbody>
            {shown.map((page) => (
              <tr key={page.id}>
                <td>
                  <Link href={`/pages/${pagePath(page.id)}`}>{page.title}</Link>
                </td>
                <td data-label="Who can open it">{page.groups.map(groupName).join(", ")}</td>
                <td data-label="In force since">{day(page.effective_from)}</td>
                <td data-label="Older versions">{older.get(page.source) ?? "None"}</td>
                <td data-label="Passages" className="num">
                  {page.passages}
                </td>
              </tr>
            ))}
          </tbody>
          <caption className="note">{plural(shown.length, "page")}</caption>
        </table>
      )}
    </div>
  );
}
