import { day, plural, seconds } from "../lib/format";
import type { Step } from "../lib/types";

const text = (value: unknown) => (typeof value === "string" ? value : "");
const count = (values: unknown) => (Array.isArray(values) ? values.length : 0);
const lastPart = (heading: string) => heading.split(" > ").slice(-1)[0];

function found(step: Step): string {
  if (step.hits.length === 0) return "nothing";
  return `${plural(step.hits.length, "passage")} from ${plural(new Set(step.hits.map((hit) => hit.document_id)).size, "page")}`;
}

/** A step in words: what the agent did, and what came of it. */
export function describe(step: Step, running: boolean): { did: string; result: string } {
  const { input, output } = step;
  if (step.error) return { did: step.name, result: `failed: ${step.error}` };
  switch (step.name) {
    case "search": {
      const date = text(input.as_of);
      return {
        did: `${running ? "Searching" : "Searched"} for “${text(input.query)}”${date ? ` as of ${day(date)}` : ""}`,
        result: running ? "" : found(step),
      };
    }
    case "read_more":
      return {
        did: step.hits[0] ? `Read on in ${step.hits[0].title}` : "Reading on",
        result: running ? "" : step.hits.length ? lastPart(step.hits[0].heading) : "nothing",
      };
    case "compare_versions":
      return {
        did: `${running ? "Comparing" : "Compared"} versions of ${step.hits[0]?.title ?? "a page"}`,
        result: running ? "" : plural(Number(output.versions ?? 0), "version"),
      };
    case "calculate":
      return {
        did: `${running ? "Working out" : "Worked out"} ${text(input.expression)}`,
        result: running ? "" : text(output.result) || text(output.error),
      };
    case "verify": {
      const problems = count(output.problems) + count(output.notes);
      return {
        did: `${running ? "Checking" : "Checked"} ${plural(Number(input.sentences ?? 1), "sentence")} against the quotes`,
        result: running ? "" : output.status === "verified" ? "all hold up" : plural(problems, "problem"),
      };
    }
    default: {
      const calls = Array.isArray(output.calls) ? output.calls.map(String) : [];
      if (running) return { did: "Thinking", result: "" };
      return { did: calls.includes("finish") ? "Wrote an answer" : "Decided what to do next", result: "" };
    }
  }
}

export function Steps({ steps }: { steps: (Step & { running?: boolean })[] }) {
  return (
    <ol className="steps">
      {steps.map((step, n) => {
        const { did, result } = describe(step, Boolean(step.running));
        return (
          <li key={n} className={`step ${step.kind}${step.running ? " running" : ""}`}>
            <span>{did}</span>
            {result && <span className="step-result">{result}</span>}
            {!step.running && <span className="step-time">{seconds(step.duration_ms)}</span>}
          </li>
        );
      })}
    </ol>
  );
}

export function stepSummary(steps: Step[]): string {
  const searches = steps.filter((step) => step.name === "search").length;
  const read = new Set(steps.flatMap((step) => step.hits.map((hit) => hit.chunk_id))).size;
  return `${plural(searches, "search", "searches")}, ${plural(read, "passage")} read`;
}
