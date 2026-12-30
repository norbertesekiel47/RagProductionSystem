import { useEffect } from "react";

/** Names the tab after what is on the screen, so that a row of tabs or the history can tell two pages apart. */
export function useTitle(title: string | undefined) {
  useEffect(() => {
    if (!title) return;
    const before = document.title;
    const mine = `${title} · Handbook`;
    document.title = mine;
    return () => {
      // The next screen may have named the tab already.
      if (document.title === mine) document.title = before;
    };
  }, [title]);
}
