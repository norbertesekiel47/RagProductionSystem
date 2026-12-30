import { reach } from "../lib/format";
import type { Person, Session } from "../lib/types";
import { Reach, ReachKey } from "./Reach";

interface Props {
  question: string;
  people: [Person, Person];
  library: Session["library"];
  onAsk: () => void;
}

/** The first thing to try: one question as two people. */
export function Contrast({ question, people, library, onAsk }: Props) {
  return (
    <section className="contrast" aria-labelledby="contrast">
      <h2 id="contrast">One question, two people</h2>
      <p className="contrast-question">{question}</p>
      <ul>
        {people.map((person) => (
          <li key={person.id}>
            <span className="badge on" aria-hidden="true">
              {person.name[0]}
            </span>
            <span>
              <b>{person.name}</b>, {person.title.toLowerCase()}
              <small>Can open {reach(person.groups, library)}</small>
            </span>
            <Reach person={person} library={library} />
          </li>
        ))}
      </ul>
      <ReachKey />
      <button type="button" className="primary" onClick={onAsk}>
        Ask as both
      </button>
    </section>
  );
}

/** The shape of it, until it is known whom to ask what. */
export function ContrastLoading() {
  return (
    <div className="contrast" role="status">
      <span className="sr-only">Loading</span>
      <div className="loading" aria-hidden="true">
        {[34, 88, 52, 70, 26].map((width) => (
          <span key={width} style={{ width: `${width}%` }} />
        ))}
      </div>
    </div>
  );
}
