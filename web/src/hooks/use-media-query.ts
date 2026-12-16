"use client";

import { useSyncExternalStore } from "react";

/** Whether a media query matches now, kept up to date. false while drawn on the server (no screen there). */
export function useMediaQuery(query: string): boolean {
  return useSyncExternalStore(
    (onChange) => {
      const list = matchMedia(query);
      list.addEventListener("change", onChange);
      return () => list.removeEventListener("change", onChange);
    },
    () => matchMedia(query).matches,
    () => false,
  );
}
