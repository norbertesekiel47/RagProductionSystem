import { useState } from "react";
import type { Mode, Person } from "../lib/types";

interface Props {
  user: Person | null;
  mode: Mode;
  onMode: (mode: Mode) => void;
  busy: boolean;
  onAsk: (question: string) => void;
  onStop: () => void;
}

const FEWEST = 3;
const MOST = 500;

/** The box for a question of one's own. */
export function Composer({ user, mode, onMode, busy, onAsk, onStop }: Props) {
  const [draft, setDraft] = useState("");
  const [short, setShort] = useState(false);
  const question = draft.trim();

  function submit() {
    if (!user) return;
    if (question.length < FEWEST) return setShort(true);
    setDraft("");
    onAsk(question);
  }

  return (
    <form
      className="composer"
      onSubmit={(event) => {
        event.preventDefault();
        submit();
      }}
    >
      <label className="sr-only" htmlFor="question">
        Your question
      </label>
      <textarea
        id="question"
        rows={2}
        maxLength={MOST}
        value={draft}
        placeholder={user ? `What does ${user.name} want to know?` : "Your question"}
        aria-describedby={short ? "question-short" : undefined}
        onChange={(event) => {
          setDraft(event.target.value);
          setShort(false);
        }}
        onKeyDown={(event) => {
          if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
            event.preventDefault();
            submit();
          }
        }}
      />
      {short && (
        <p className="note composer-short" id="question-short" role="alert">
          A question needs at least three letters.
        </p>
      )}
      <div className="composer-foot">
        <label className="mode">
          <span>Answer with</span>
          <select value={mode} onChange={(event) => onMode(event.target.value as Mode)}>
            <option value="agent">the agent</option>
            <option value="plain">one search</option>
          </select>
        </label>
        {draft.length > MOST - 100 && (
          <span className="note">
            {draft.length} of {MOST}
          </span>
        )}
        {busy ? (
          // It takes the place of Ask, so the second click of a double click lands here.
          <button type="button" onClick={(event) => event.detail < 2 && onStop()}>
            Stop
          </button>
        ) : (
          <button type="submit" className="primary" disabled={!user || question.length < FEWEST}>
            Ask
          </button>
        )}
      </div>
    </form>
  );
}
