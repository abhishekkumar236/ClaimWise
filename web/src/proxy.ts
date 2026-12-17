import { NextResponse, type NextRequest } from "next/server";
import { safeNext } from "@/lib/validation";

// A quick check before a page is sent, from the csrf_token cookie alone (set at login, lives as long as the refresh
// token, deleted at logout and when a refresh fails). It is only a hint: the API checks every request, and the app
// frame sends an ended session to /login itself (D45).
//   - App pages without the cookie go to /login at once, instead of drawing the app and then leaving (D45).
//   - /login and /signup with the cookie go into the app (D51): nobody is offered a second login. A stale cookie
//     can't bounce between the two: the app's first failed refresh deletes it, and the app is left for /login only
//     when the API answered 401, never when it couldn't be reached.
const ENTRY_PAGES = new Set(["/login", "/signup"]);

export function proxy(request: NextRequest) {
  const hasSession = request.cookies.has("csrf_token");
  if (ENTRY_PAGES.has(request.nextUrl.pathname)) {
    if (!hasSession) return NextResponse.next();
    // ?next= is where the visitor was going; only a path on this site is followed
    return NextResponse.redirect(new URL(safeNext(request.nextUrl.searchParams.get("next")), request.url));
  }
  if (hasSession) return NextResponse.next();
  const login = new URL("/login", request.url);
  login.searchParams.set("next", request.nextUrl.pathname);
  return NextResponse.redirect(login);
}

export const config = {
  matcher: ["/ask", "/documents/:path*", "/account", "/users", "/login", "/signup"],
};
