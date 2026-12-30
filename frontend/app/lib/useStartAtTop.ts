"use client";

import { useEffect } from "react";

/** Start a newly opened screen at its top. On a phone, Next.js keeps the scroll position of the list it came from. */
export function useStartAtTop(key: string) {
  useEffect(() => {
    if (!window.location.hash) window.scrollTo?.({ top: 0, behavior: "instant" });
  }, [key]);
}
