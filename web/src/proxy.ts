import { NextResponse, type NextRequest } from "next/server";

// D45: a quick check before a logged-in page is sent. No csrf_token cookie means no session in this browser (it is
// set at login, lives as long as the refresh token, and is cleared at logout), so go to /login at once instead of
// drawing the app and then leaving. It is only a hint: the API checks every request, and the app sends an ended
// session to /login itself. There is deliberately no redirect the other way (/login -> /ask): a stale cookie would
// then bounce between the two pages.
export function proxy(request: NextRequest) {
  if (request.cookies.has("csrf_token")) return NextResponse.next();
  const login = new URL("/login", request.url);
  login.searchParams.set("next", request.nextUrl.pathname);
  return NextResponse.redirect(login);
}

export const config = {
  matcher: ["/ask", "/documents/:path*", "/account", "/users"],
};
