import { groupName } from "../lib/format";
import type { HandbookPage, Person } from "../lib/types";

interface Props {
  person: Person;
  library: { name: string; pages: number }[];
  /** The pages that were quoted, to this person or to the one next to them. */
  quoted?: HandbookPage[];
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
