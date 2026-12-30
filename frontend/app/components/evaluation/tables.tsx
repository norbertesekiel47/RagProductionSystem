import { dollars, percent } from "../../lib/format";
import { CATEGORY, type Calibration, type RetrievalRow, type Summary, type SystemResult } from "../../lib/results";

const share = ({ count, of }: { count: number; of: number }) => `${count} of ${of}`;

/** What ships goes first, so that it is in view on a phone. The others follow in the order of the chart. */
const shippedFirst = (systems: SystemResult[]) => [...systems.slice(-1), ...systems.slice(0, -1)];

export function SystemsTable({ systems: all }: { systems: SystemResult[] }) {
  const systems = shippedFirst(all);
  const rows: { label: string; note: string; show: (system: SystemResult) => string }[] = [
    { label: "Right", note: "a correct answer, or a refusal where that is right", show: (s) => percent(s.right.value) },
    { label: "Had the evidence", note: "needed sentences the model got to read", show: (s) => percent(s.found_evidence.value) },
    { label: "Made up", note: "said something false, or answered with no source", show: (s) => percent(s.made_up.value) },
    { label: "Gave up", note: "refused a question the pages do answer", show: (s) => percent(s.wrongly_refused.value) },
    { label: "Answered off-limits questions", note: "all tries", show: (s) => share(s.restricted_answered) },
    {
      label: "Right when it says “verified”",
      note: "how far the badge can be trusted",
      show: (s) => (s.verified.count ? `${percent(s.verified.right / s.verified.count)} of ${s.verified.count}` : "No badge"),
    },
    {
      label: "Right, but “not verified”",
      note: "good answers the check held back",
      show: (s) => (s.verified.count ? `${s.verified.missed} of ${s.verified.of}` : "No badge"),
    },
    { label: "Typical time", note: "half the answers were faster", show: (s) => `${s.seconds_p50.toFixed(1)} s` },
    { label: "Slow answers", note: "1 in 20 took longer", show: (s) => (s.seconds_p95 === null ? "Too few" : `${s.seconds_p95.toFixed(1)} s`) },
    { label: "Cost of one answer", note: "model calls only", show: (s) => dollars(s.cost_usd) },
  ];
  return (
    <div className="scroll-x" tabIndex={0} role="region" aria-label="Every system in numbers">
      <table className="matrix">
        <thead>
          <tr>
            <td />
            {systems.map((system) => (
              <th key={system.id} scope="col">
                {system.name}
                <small>{system.model}</small>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.label}>
              <th scope="row">
                {row.label}
                <small>{row.note}</small>
              </th>
              {systems.map((system) => (
                <td key={system.id}>{row.show(system)}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function CategoryTable({ summary }: { summary: Summary }) {
  const systems = shippedFirst(summary.systems);
  return (
    <div className="scroll-x" tabIndex={0} role="region" aria-label="Share right for each kind of question">
      <table className="matrix heat">
        <thead>
          <tr>
            <td />
            {systems.map((system) => (
              <th key={system.id} scope="col">
                {system.name}
                <small>{system.model}</small>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {Object.entries(CATEGORY).map(([key, label]) => (
            <tr key={key}>
              <th scope="row">
                {label}
                <small>{summary.categories[key] ?? 0} questions</small>
              </th>
              {systems.map((system) => {
                const value = system.by_category[key];
                return value === undefined ? (
                  <td key={system.id}>None</td>
                ) : (
                  <td key={system.id} style={{ "--share": value } as React.CSSProperties}>
                    {percent(value)}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Bar({ value }: { value: number }) {
  return (
    <span className="bar-cell">
      <span aria-hidden="true">
        <i style={{ width: percent(value) }} />
      </span>
      {percent(value)}
    </span>
  );
}

export function RetrievalTable({ rows }: { rows: RetrievalRow[] }) {
  return (
    <div className="scroll-x" tabIndex={0} role="region" aria-label="What each part of search adds">
      <table className="retrieval">
        <thead>
          <tr>
            <th scope="col">Search with</th>
            <th scope="col">Evidence found</th>
            <th scope="col">Name alone</th>
            <th scope="col">Name in a sentence</th>
            <th scope="col" className="num">
              Time
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.name} className={row.detail.includes("ships") ? "ours" : ""}>
              <th scope="row">
                {row.name}
                <small>{row.detail}</small>
              </th>
              <td>
                <Bar value={row.recall} />
              </td>
              <td>
                <Bar value={row.name_recall} />
              </td>
              <td>
                <Bar value={row.name_in_sentence_recall} />
              </td>
              <td className="num">{row.ms_p50 === null ? "Not timed" : `${Math.round(row.ms_p50)} ms`}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function JudgeTable({ calibration }: { calibration: Calibration }) {
  return (
    <table className="judge">
      <thead>
        <tr>
          <th scope="col">The judge was given</th>
          <th scope="col">Right grade</th>
          <th scope="col" className="num">
            It gave that grade
          </th>
        </tr>
      </thead>
      <tbody>
        {calibration.kinds.map((row) => (
          <tr key={row.kind}>
            <th scope="row">{row.kind[0].toUpperCase() + row.kind.slice(1)}</th>
            <td>{row.expected.join(" or ")}</td>
            <td className="num">
              {row.agreed} of {row.of}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
