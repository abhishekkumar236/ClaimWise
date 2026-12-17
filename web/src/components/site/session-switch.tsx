"use client";

import type { ReactNode } from "react";
import { useSessionHint } from "@/hooks/use-session-hint";

/** Shows `loggedIn` to a browser with a login and `loggedOut` to everyone else (D51). The marketing page is built
 *  ahead of time, so its HTML holds `loggedOut`, kept invisible (but taking its space) until the browser knows:
 *  a logged-in visitor never sees "Log in" flash up first. */
export function SessionSwitch({ loggedIn, loggedOut }: { loggedIn: ReactNode; loggedOut: ReactNode }) {
  const session = useSessionHint();
  if (session) return loggedIn;
  if (session === false) return loggedOut;
  return <span className="invisible contents">{loggedOut}</span>;
}
