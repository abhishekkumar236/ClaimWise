"use client";

import { useSyncExternalStore } from "react";

const noChanges = () => () => undefined;
const hasSessionCookie = () => document.cookie.split(";").some((part) => part.trim().startsWith("csrf_token="));

/** Does this browser hold a login (D51)? true / false, or null while the page is drawn on the server (no cookies
 *  there; React then fills in the browser's answer without a mismatch). Only a hint, read from the csrf_token cookie
 *  like proxy.ts does: the API checks the real session when the app opens. */
export function useSessionHint(): boolean | null {
  return useSyncExternalStore(noChanges, hasSessionCookie, () => null);
}
