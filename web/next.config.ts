import type { NextConfig } from "next";

// Where FastAPI listens. `uv run claimwise` = http://localhost:8000; the Docker stack's gateway = http://localhost:8080.
// Set it in .env.local (see .env.example). Read on the server only: the browser always calls /api/v1 on this address.
const apiOrigin = process.env.CLAIMWISE_API_ORIGIN ?? "http://localhost:8000";

const nextConfig: NextConfig = {
  // D50: the Docker build sets NEXT_OUTPUT=standalone, so `next build` writes .next/standalone, a server with only the
  // files it needs. Not on by default: `next start` (npm run start) warns that it doesn't support standalone output.
  output: process.env.NEXT_OUTPUT === "standalone" ? "standalone" : undefined,
  reactCompiler: true, // memoises components for us, so no hand-written useMemo/useCallback
  poweredByHeader: false, // no "X-Powered-By: Next.js" in every response
  // D49: Next's gzip wraps forwarded responses too and held the whole /ask stream back until it ended (measured:
  // one piece at 3 s). Compression belongs to the proxy in front (nginx, D38), which leaves text/event-stream alone.
  compress: false,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  // D38: one address for pages and API in development. The browser calls /api/v1/... here, Next.js forwards it to
  // FastAPI, and the cookies (incl. refresh_token, path /api/v1/auth) and the X-CSRF-Token header pass unchanged.
  // In production nginx does this routing and the rewrite is never reached.
  async rewrites() {
    return [{ source: "/api/v1/:path*", destination: `${apiOrigin}/api/v1/:path*` }];
  },
};

export default nextConfig;
