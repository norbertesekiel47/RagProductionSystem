import { percent } from "../../lib/format";
import type { SystemResult } from "../../lib/results";

const TICKS = [0, 25, 50, 75, 100];

/** Share of questions answered right: a dot for each system, and a bar for its 95% interval. */
export function RangePlot({ systems, highlight }: { systems: SystemResult[]; highlight: string }) {
  return (
    <figure className="range-plot">
      <ul>
        {systems.map((system) => {
          const { value, low, high } = system.right;
          return (
            <li key={system.id} className={system.id === highlight ? "ours" : ""} tabIndex={0}>
              <span className="range-name">
                <b>{system.name}</b>
                <small>
                  {system.detail}, <span className="nobr">{system.model}</span>,{" "}
                  <span className="nobr">{system.runs === 1 ? "1 run" : `${system.runs} runs`}</span>
                </small>
              </span>
              <span className="range-track" aria-hidden="true">
                {TICKS.map((tick) => (
                  <i key={tick} style={{ left: `${tick}%` }} />
                ))}
                <span className="range-bar" style={{ left: `${low * 100}%`, right: `${100 - high * 100}%` }} />
                <span className="range-dot" style={{ left: `${value * 100}%` }} />
              </span>
              <span className="range-value">{percent(value)}</span>
              <span className="range-tip" role="note">
                {percent(low)} to {percent(high)} with 95% confidence.{" "}
                {system.runs > 1
                  ? `${system.runs} runs: ${system.right_per_run.join(", ")} of ${system.questions}.`
                  : `One run: ${system.right_per_run[0]} of ${system.questions}.`}
              </span>
            </li>
          );
        })}
      </ul>
      <div className="range-axis" aria-hidden="true">
        {TICKS.map((tick) => (
          <span key={tick} style={{ left: `${tick}%` }}>
            {tick}%
          </span>
        ))}
      </div>
    </figure>
  );
}
