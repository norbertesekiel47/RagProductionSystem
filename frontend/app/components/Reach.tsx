import { groupName } from "../lib/format";
import type { HandbookPage, Person } from "../lib/types";

interface Props {
  person: Person;
  library: { name: string; pages: number }[];
  /** The pages that were quoted, to this person or to the one next to them. */
  quoted?: HandbookPage[];
}

/** What the marks mean. */
export function ReachKey({ quoted = false }: { quoted?: boolean }) {
  return (
    <p className="reach-key note">
      <span>Each bar is a page:</span>
      <span>
        <i /> can open
      </span>
      <span>
        <i className="closed" /> can&apos;t
      </span>
      {quoted && (
        <span>
          <i className="lit" /> quoted
        </span>
      )}
    </p>
  );
}

/** The whole library as one row of marks: filled where this person may read, hollow where not. A quoted page is lit
    in the same place for everyone, so the row shows at a glance who could reach it. */
export function Reach({ person, library, quoted = [] }: Props) {
  return (
    <span className="reach" aria-hidden="true">
      {library.map((shelf) => {
        const lit = quoted.filter((page) => page.groups[0] === shelf.name).length;
        return (
          <span
            key={shelf.name}
            className={person.groups.includes(shelf.name) ? undefined : "closed"}
            title={groupName(shelf.name)}
          >
            {Array.from({ length: shelf.pages }, (_, n) => (
              <i key={n} className={n < lit ? "lit" : undefined} />
            ))}
          </span>
        );
      })}
    </span>
  );
}
