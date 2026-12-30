import { flushSync } from "react-dom";

const NAME = "page";
const sheetOf = (id: string) => document.querySelector<HTMLElement>(`.library [data-page="${CSS.escape(id)}"]`);

function canMorph(): boolean {
  return (
    typeof document.startViewTransition === "function" &&
    window.matchMedia("(min-width: 1101px) and (prefers-reduced-motion: no-preference)").matches
  );
}

/** The styles time the two directions differently, so they need to know which one this is. */
function morph(motion: "open" | "close", update: () => void) {
  document.documentElement.dataset.pageMotion = motion;
  return document.startViewTransition(update).finished;
}

/** Open a page so that its small sheet on the shelf grows into it. Without support for that, it just opens. */
export function openFromShelf(id: string, update: () => void) {
  const sheet = canMorph() ? sheetOf(id) : null;
  if (!sheet) return update();
  sheet.style.viewTransitionName = NAME;
  void morph("open", () => flushSync(update));
}

/** Close a page so that it goes back to its place on the shelf. */
export function returnToShelf(id: string, update: () => void) {
  if (!canMorph()) return update();
  let sheet: HTMLElement | null = null;
  const finished = morph("close", () => {
    flushSync(update);
    sheet = sheetOf(id);
    if (sheet) sheet.style.viewTransitionName = NAME;
  });
  const clear = () => sheet?.style.removeProperty("view-transition-name");
  finished.then(clear, clear);
}
