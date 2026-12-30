"use client";

import { useSyncExternalStore } from "react";
import { MoonIcon, SunIcon } from "./icons";

type Theme = "light" | "dark";

function subscribe(changed: () => void) {
  window.addEventListener("themechange", changed);
  return () => window.removeEventListener("themechange", changed);
}

function current(): Theme {
  const chosen = document.documentElement.dataset.theme;
  if (chosen === "light" || chosen === "dark") return chosen;
  return window.matchMedia?.("(prefers-color-scheme: light)").matches ? "light" : "dark";
}

export function ThemeToggle() {
  const theme = useSyncExternalStore(subscribe, current, () => "dark" as Theme);
  const next = theme === "light" ? "dark" : "light";

  function toggle() {
    document.documentElement.dataset.theme = next;
    try {
      localStorage.setItem("theme", next);
    } catch {
      /* private browsing: the choice lasts for this page */
    }
    window.dispatchEvent(new Event("themechange"));
  }

  return (
    <button type="button" className="icon-button" onClick={toggle} aria-label={`Use the ${next} theme`}>
      {theme === "light" ? <MoonIcon /> : <SunIcon />}
    </button>
  );
}
