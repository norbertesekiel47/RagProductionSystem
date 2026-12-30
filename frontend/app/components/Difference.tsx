import { groupName, plural } from "../lib/format";
import { gaps, type Turn } from "../lib/turns";
import type { HandbookPage } from "../lib/types";
import { numberQuotes } from "./AnswerView";
import { ReachKey } from "./Reach";
import { StatusMark } from "./StatusMark";

const and = new Intl.ListFormat("en", { type: "conjunction" });
const titlesOf = (pages: HandbookPage[]) => [...new Set(pages.map((page) => page.title))];
const groupsOf = (pages: HandbookPage[]) => and.format([...new Set(pages.map((page) => groupName(page.groups[0])))]);

/** People who miss the same pages and were told the same are named together. */
function together(turns: Turn[]) {
  const found = new Map<string, { names: string[]; pages: HandbookPage[]; toldNothing: boolean }>();
  for (const { person, pages, toldNothing } of gaps(turns)) {
    if (pages.length === 0) continue;
    const key = `${toldNothing} ${pages.map((page) => page.id).join()}`;
    const names = [...(found.get(key)?.names ?? []), person.name];
    found.set(key, { names, pages, toldNothing });
  }
  return [...found.values()];
}

function Reason({ turns }: { turns: Turn[] }) {
  const closed = together(turns);
  if (closed.length === 0)
    return <p>Not access. Everyone here can open every page that was quoted, so any difference is the agent&apos;s.</p>;
  return closed.map(({ names, pages, toldNothing }) => {
    const titles = titlesOf(pages); // two versions of a page have one title
    const [it, one] = titles.length === 1 ? ["it", "a page"] : ["them", "pages"];
    const told = names.length === 1 ? `${names[0]} is` : "they are";
    return (
      <p key={names.join()}>
        {and.format(names)} can&apos;t open <b>{and.format(titles)}</b>, {one} for {groupsOf(pages)}. The database hid{" "}
        {it} from the agent too{toldNothing && `, so ${told} told only that nothing was found`}.
      </p>
    );
  });
}

function show(turn: Turn) {
  const card = document.getElementById(`turn-${turn.key}`);
  card?.scrollIntoView?.({ block: "start", behavior: "smooth" });
  card?.focus({ preventScroll: true });
}

/** Above two answers: how each one ended, and why they differ. The answers never say why themselves, because only
    someone who has seen both can know. */
export function Difference({ turns }: { turns: Turn[] }) {
  const done = turns.every((turn) => turn.state !== "running");
  const quoted = turns.some((turn) => Object.keys(turn.pages).length > 0);
  return (
    <div className="difference">
      <ul className="outcomes">
        {turns.map((turn) => {
          const quotes = turn.answer ? numberQuotes(turn.answer).size : 0;
          return (
            <li key={turn.key}>
              <button type="button" onClick={() => show(turn)}>
                <span className="badge on" aria-hidden="true">
                  {turn.person.name[0]}
                </span>
                <b>{turn.person.name}</b>
                {turn.answer ? (
                  <StatusMark status={turn.answer.status} />
                ) : (
                  <span className="status quiet">{turn.state === "running" ? "Searching…" : "No answer"}</span>
                )}
                {quotes > 0 && <small>{plural(quotes, "quote")}</small>}
              </button>
            </li>
          );
        })}
      </ul>
      {!done && (
        <>
          <h3>Asked at the same moment</h3>
          <p>The database shows each of them their own pages. The agent gets to see those and no others.</p>
        </>
      )}
      {done && quoted && (
        <>
          <h3>What made the difference</h3>
          <Reason turns={turns} />
        </>
      )}
      <ReachKey quoted />
    </div>
  );
}
