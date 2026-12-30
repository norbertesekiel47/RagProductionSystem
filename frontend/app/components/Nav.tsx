"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { useAsking } from "../lib/asking";
import { groupName } from "../lib/format";
import { useSession } from "../lib/session";
import type { Person } from "../lib/types";
import { AskIcon, CloseIcon, EvaluationIcon, MenuIcon, PagesIcon, RedTeamIcon, RunsIcon } from "./icons";
import { ThemeToggle } from "./ThemeToggle";

const LINKS = [
  { href: "/", label: "Ask", Icon: AskIcon },
  { href: "/pages", label: "Pages", Icon: PagesIcon },
  { href: "/runs", label: "Runs", Icon: RunsIcon },
  { href: "/evaluation", label: "Evaluation", Icon: EvaluationIcon },
  { href: "/red-team", label: "Red team", Icon: RedTeamIcon },
];

function Brand({ onClick }: { onClick?: () => void }) {
  return (
    <Link href="/" className="brand" onClick={onClick}>
      <svg viewBox="0 0 24 24" aria-hidden="true">
        <rect x="3" y="2" width="18" height="20" rx="3.5" fill="var(--accent)" />
        <path d="M7 7.5h10M7 16.5h7" stroke="var(--on-accent)" strokeWidth="1.8" strokeLinecap="round" />
        <rect x="6" y="10" width="12" height="4" rx="1" fill="var(--ink-line)" />
      </svg>
      Handbook
    </Link>
  );
}

function People({ onPick }: { onPick: () => void }) {
  const { session, signIn } = useSession();
  const { turns, askAs } = useAsking();
  const [problem, setProblem] = useState("");
  // With an answer on the screen, picking someone asks them the same question. The answers stay side by side.
  const asked = usePathname() === "/" ? turns[0] : undefined;
  if (!session) return null;

  async function pick(person: Person) {
    if (person.id === session?.user?.id) return onPick();
    setProblem("");
    if (asked) {
      onPick();
      return askAs(person, asked.question, asked.mode);
    }
    try {
      await signIn(person.id);
      onPick();
    } catch {
      setProblem("Could not switch. Please try again.");
    }
  }

  return (
    <section className="people" aria-label="Who is asking">
      <h2>{asked ? "Ask the same as" : "Ask as"}</h2>
      {session.people.map((person) => (
        <button
          key={person.id}
          type="button"
          className="person"
          aria-pressed={session.user?.id === person.id}
          title={`Opens: ${person.groups.map(groupName).join(", ")}`}
          onClick={() => void pick(person)}
        >
          <span className="badge" aria-hidden="true">
            {person.name[0]}
          </span>
          <span>
            <b>{person.name}</b>
            <small>{person.title}</small>
          </span>
        </button>
      ))}
      {problem && (
        <p className="notice bad" role="alert">
          {problem}
        </p>
      )}
    </section>
  );
}

export default function Nav() {
  const path = usePathname() ?? "/";
  const { session } = useSession();
  const [open, setOpen] = useState(false);
  const close = () => setOpen(false);

  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => event.key === "Escape" && setOpen(false);
    window.addEventListener("keydown", onKey);
    document.body.style.overflow = "hidden";
    return () => {
      window.removeEventListener("keydown", onKey);
      document.body.style.overflow = "";
    };
  }, [open]);

  return (
    <>
      <header className="topbar">
        <button
          type="button"
          className="icon-button"
          aria-label={open ? "Close the menu" : "Open the menu"}
          aria-expanded={open}
          aria-controls="side"
          onClick={() => setOpen(!open)}
        >
          {open ? <CloseIcon /> : <MenuIcon />}
        </button>
        <Brand onClick={close} />
        {session?.user && (
          <button type="button" className="plain" onClick={() => setOpen(true)}>
            <span className="badge on" aria-hidden="true">
              {session.user.name[0]}
            </span>
            {session.user.name}
            <span className="sr-only">is asking. Change person.</span>
          </button>
        )}
      </header>
      <button
        type="button"
        className={`scrim${open ? " open" : ""}`}
        tabIndex={-1}
        aria-hidden="true"
        onClick={close}
      />
      <div id="side" className={`side${open ? " open" : ""}`}>
        <Brand onClick={close} />
        <nav className="nav" aria-label="Main">
          <ul>
            {LINKS.map(({ href, label, Icon }) => (
              <li key={href}>
                <Link
                  href={href}
                  onClick={close}
                  aria-current={(href === "/" ? path === "/" : path.startsWith(href)) ? "page" : undefined}
                >
                  <Icon />
                  {label}
                </Link>
              </li>
            ))}
          </ul>
        </nav>
        <People onPick={close} />
        <div className="side-foot">
          <p>
            Page text from the GitLab handbook, CC BY-SA 4.0. The people and who may open what are made up for this
            demo.
          </p>
          <ThemeToggle />
        </div>
      </div>
    </>
  );
}
