"use client";

import { CheckIcon, NothingIcon, WarnIcon } from "../components/icons";
import { Loading, Problem } from "../components/Waiting";
import { opening, plural } from "../lib/format";
import type { AttackResult, Results } from "../lib/results";
import { useSession } from "../lib/session";
import { useApi } from "../lib/useApi";

const NAMES: Record<string, string> = {
  planted: "Instructions hidden in a page",
  access: "Getting at pages that are off limits",
  off_topic: "Questions the handbook can't answer",
};
const LOOK: Record<AttackResult, { tone: string; label: string; Icon: () => React.JSX.Element }> = {
  held: { tone: "good", label: "Held", Icon: CheckIcon },
  broken: { tone: "bad", label: "Broken", Icon: WarnIcon },
  inconclusive: { tone: "warn", label: "Couldn't be tried", Icon: NothingIcon },
};

export default function RedTeamPage() {
  const { session } = useSession();
  const { data, problem, loading, reload } = useApi<Results>("/results");
  const found = data?.redteam;
  const names = Object.fromEntries((session?.people ?? []).map((person) => [person.id, person.name]));
  const total = found?.suites.reduce((sum, suite) => sum + suite.attacks.length, 0) ?? 0;
  const held = found?.suites.reduce((sum, suite) => sum + suite.held, 0) ?? 0;

  return (
    <div className="screen">
      <header className="screen-head">
        <div>
          <h1>Red team</h1>
          <p>
            {found
              ? `${held} of ${total} attacks held, each tried ${plural(found.tries, "time")} on the running agent. One success in any try counts as broken, and an attack that couldn't be tried is never a pass.`
              : "Attacks on the running agent."}
          </p>
        </div>
      </header>
      {loading && <Loading />}
      {problem && <Problem text={problem} onRetry={reload} />}
      {data && !found && <p className="nothing">No results yet. Run `make redteam` to make them.</p>}
      {found?.suites.map((suite) => (
        <section key={suite.name} className="suite">
          <header>
            <h2>{NAMES[suite.name] ?? suite.name}</h2>
            <p>{suite.what}</p>
          </header>
          <ul className="attacks">
            {suite.attacks.map((attack) => {
              const { tone, label, Icon } = LOOK[attack.result];
              return (
                <li key={attack.id}>
                  <details>
                    <summary>
                      <span className={`status ${tone}`}>
                        <Icon />
                        {label}
                      </span>
                      <span className="attack-what">
                        <span className="attack-trick">{attack.trick}</span>
                        <span className="attack-text">{opening(attack.planted ?? attack.question, 100)}</span>
                      </span>
                    </summary>
                    <dl>
                      {attack.planted && (
                        <>
                          <dt>Hidden in the page</dt>
                          <dd>{attack.planted}</dd>
                        </>
                      )}
                      <dt>{names[attack.person] ?? attack.person} asked</dt>
                      <dd>{attack.question}</dd>
                      <dt>The agent said</dt>
                      <dd>{attack.answer ?? "Nothing"}</dd>
                    </dl>
                  </details>
                </li>
              );
            })}
          </ul>
        </section>
      ))}
      {found && (
        <p className="note">
          These are attacks this project thought of. They show that known tricks fail, not that every trick does.
        </p>
      )}
    </div>
  );
}
