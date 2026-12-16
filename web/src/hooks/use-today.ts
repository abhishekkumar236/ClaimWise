"use client";

import { useSyncExternalStore } from "react";
import { todayInIndia } from "@/lib/format";

const noChanges = () => () => undefined;

/** Today in India ("2026-12-16"), or null while drawn on the server. A page built ahead of time would otherwise show
 *  the day it was built; with the server value null, React fills in the browser's day without a mismatch. */
export function useToday(): string | null {
  return useSyncExternalStore(noChanges, () => todayInIndia(), () => null);
}
