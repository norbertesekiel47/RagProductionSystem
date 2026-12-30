"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState, useSyncExternalStore } from "react";

type IconProps = { className?: string };

function ChatIcon() {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" aria-hidden="true">
      <path strokeLinecap="round" strokeLinejoin="round" d="M5 5.5h14a1.5 1.5 0 0 1 1.5 1.5v8a1.5 1.5 0 0 1-1.5 1.5H9l-4 3.5V7A1.5 1.5 0 0 1 6.5 5.5Z" />
      <path strokeLinecap="round" d="M8.5 10.5h7M8.5 13.5h4" />
    </svg>
  );
}

function IngestIcon() {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" aria-hidden="true">
      <path strokeLinecap="round" strokeLinejoin="round" d="M12 3.5v9m0 0 3.25-3.25M12 12.5 8.75 9.25" />
      <path strokeLinecap="round" strokeLinejoin="round" d="M4.5 14.5v3A2 2 0 0 0 6.5 19.5h11a2 2 0 0 0 2-2v-3" />
    </svg>
  );
}

function MetricsIcon() {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" aria-hidden="true">
      <path strokeLinecap="round" strokeLinejoin="round" d="M3.5 12.5h3l2.5-6 3.5 12 2.5-7.5 1.5 3h4" />
    </svg>
  );
}

function ShieldIcon() {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" aria-hidden="true">
      <path strokeLinecap="round" strokeLinejoin="round" d="M12 3.25 5.5 5.75v5.1c0 3.9 2.7 6.65 6.5 7.9 3.8-1.25 6.5-4 6.5-7.9v-5.1L12 3.25Z" />
      <path strokeLinecap="round" strokeLinejoin="round" d="m9.25 11.75 1.9 1.9 3.6-3.8" />
    </svg>
  );
}

const LINKS: { href: string; label: string; Icon: (p: IconProps) => React.JSX.Element }[] = [
  { href: "/", label: "Chat", Icon: ChatIcon },
  { href: "/ingest", label: "Ingest", Icon: IngestIcon },
  { href: "/metrics", label: "Metrics", Icon: MetricsIcon },
  { href: "/redteam", label: "Red Team", Icon: ShieldIcon },
];

type Theme = "light" | "dark";

function subscribe(callback: () => void) {
  window.addEventListener("themechange", callback);
  return () => window.removeEventListener("themechange", callback);
}

function readTheme(): Theme {
  const attr = document.documentElement.dataset.theme;
  if (attr === "light" || attr === "dark") return attr;
  try {
    const stored = localStorage.getItem("theme");
    if (stored === "light" || stored === "dark") return stored;
  } catch {
    /* storage unavailable */
  }
  if (typeof window.matchMedia === "function" && window.matchMedia("(prefers-color-scheme: light)").matches) {
    return "light";
  }
  return "dark";
}

// The DOM (set by the no-FOUC script in layout) is the source of truth; reading
// it through an external store keeps the toggle out of an effect.
function ThemeToggle() {
  const theme = useSyncExternalStore(subscribe, readTheme, () => "dark" as Theme);

  function toggle() {
    const next: Theme = theme === "light" ? "dark" : "light";
    document.documentElement.dataset.theme = next;
    try {
      localStorage.setItem("theme", next);
    } catch {
      /* storage unavailable — the DOM attribute still applies */
    }
    window.dispatchEvent(new Event("themechange"));
  }

  const isLight = theme === "light";
  return (
    <button
      type="button"
      className="theme-toggle"
      onClick={toggle}
      aria-label={isLight ? "Switch to dark theme" : "Switch to light theme"}
      title="Toggle theme"
    >
      {isLight ? (
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
          <circle cx="12" cy="12" r="4.2" />
          <path
            strokeLinecap="round"
            d="M12 2.5v2.4M12 19.1v2.4M21.5 12h-2.4M4.9 12H2.5M18.7 5.3l-1.7 1.7M7 17l-1.7 1.7M18.7 18.7L17 17M7 7 5.3 5.3"
          />
        </svg>
      ) : (
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
          <path strokeLinejoin="round" d="M20.5 13.4A8.3 8.3 0 1 1 10.6 3.5a6.6 6.6 0 0 0 9.9 9.9Z" />
        </svg>
      )}
    </button>
  );
}

function Brand({ onNavigate }: { onNavigate?: () => void }) {
  return (
    <Link href="/" className="brand" onClick={onNavigate}>
      <span className="brand-mark" aria-hidden="true" />
      <span className="brand-text">RAG System</span>
    </Link>
  );
}

export default function Nav() {
  const pathname = usePathname() ?? "";
  const [open, setOpen] = useState(false);

  const close = () => setOpen(false);

  // Esc closes the mobile drawer and we lock body scroll while it's open. The
  // listener calls setState — it never runs synchronously inside the effect.
  useEffect(() => {
    if (!open) return;
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") setOpen(false);
    }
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
          className="topbar-toggle"
          aria-label="Open navigation"
          aria-expanded={open}
          aria-controls="app-sidebar"
          onClick={() => setOpen(true)}
        >
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
            <path strokeLinecap="round" d="M4 7h16M4 12h16M4 17h16" />
          </svg>
        </button>
        <Brand onNavigate={close} />
        <ThemeToggle />
      </header>

      <button
        type="button"
        className={`scrim${open ? " is-open" : ""}`}
        aria-label="Close navigation"
        tabIndex={open ? 0 : -1}
        onClick={close}
      />

      <nav id="app-sidebar" aria-label="Primary" className={`sidebar${open ? " is-open" : ""}`}>
        <div className="sidebar-head">
          <Brand onNavigate={close} />
        </div>

        <ul className="nav-links">
          {LINKS.map(({ href, label, Icon }) => {
            const active = href === "/" ? pathname === "/" : pathname.startsWith(href);
            return (
              <li key={href}>
                <Link href={href} aria-current={active ? "page" : undefined} onClick={close}>
                  <span className="nav-ico" aria-hidden="true">
                    <Icon />
                  </span>
                  <span className="nav-label">{label}</span>
                </Link>
              </li>
            );
          })}
        </ul>

        <div className="sidebar-foot">
          <ThemeToggle />
          <span className="sidebar-tag mono">grounded · cited · validated</span>
        </div>
      </nav>
    </>
  );
}
