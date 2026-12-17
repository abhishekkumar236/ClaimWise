# ClaimWise web

The website and the app for ClaimWise: the marketing page, login and signup, Ask, documents, account and users.
It talks only to the FastAPI backend in the folder above. Decisions are in [../docs/feature-plan.md](../docs/feature-plan.md)
(D38–D49); the design it was built from is in [../docs/design/](../docs/design/).

## Run it

1. Start the API first. Either the Docker stack (`docker compose up` in the folder above, on http://localhost:8080) or
   `uv run claimwise` (on http://localhost:8000).
2. Copy `.env.example` to `.env.local` and set `CLAIMWISE_API_ORIGIN` to the API's address from step 1.
   The file holds addresses only, no secrets.
3. `npm install` (Node 24).
4. `npm run dev` for development, or `npm run build` then `npm run start` to run what production runs.
5. Open http://localhost:3000.

**In Docker (D50):** `docker compose up -d --build` in the folder above also builds and starts the `web` service.
The gateway serves it with the API on one address, **http://localhost:8080**: `/api/`, `/docs` and `/health` go to
the API, everything else to the web app. Only the web app after a change: `docker compose up -d --build web`.
The image runs Next.js's standalone server (the Docker build sets `NEXT_OUTPUT=standalone`), holds no `.env`, and
takes the site's public address as a build argument: set `WEB_SITE_URL` for a real domain (default
`http://localhost:8080`).

| Command | What it does |
|---|---|
| `npm run dev` | Development server with hot reload |
| `npm run build` / `npm run start` | Production build, then serve it |
| `npm test` | Vitest: the logic that needs no browser |
| `npm run typecheck` | `tsc --noEmit` (strict, `noUncheckedIndexedAccess`) |
| `npm run lint` | ESLint (Next.js rules, React Compiler and hooks rules) |

`next build` and `tsc` need the route types: if `tsc` complains about `PageProps` or `.next/types`, run
`npx next typegen` once.

## How a request travels

1. The browser only ever calls its own address: `/api/v1/...` on http://localhost:3000 (D38).
2. Next.js forwards that path to FastAPI (`rewrites()` in `next.config.ts`). Cookies pass both ways unchanged:
   `access_token` (15 minutes), `refresh_token` (30 days, sent only to `/api/v1/auth`), `csrf_token` (readable by the page).
3. `ApiClient` (`src/lib/api/client.ts`) copies `csrf_token` into the `X-CSRF-Token` header on every change
   (POST, PATCH, DELETE).
4. On a 401 it calls `/auth/refresh` once (one refresh at a time, even across tabs), then repeats the request.
5. If the refresh fails with a 401, the session has ended: the API deletes the login cookies, and the app frame opens
   `/login?next=<this page>` with a full page load, so nothing of the old session stays in memory (D45). A refresh that
   gets no answer or a 5xx is not a logout: it is shown as "can't be reached" (D51).
6. Logged in already? `proxy.ts` sends `/login` and `/signup` into the app, and the marketing page shows "Open
   ClaimWise" instead of Log in / Create account (D51).
7. Errors arrive as `{"detail": {"code", "message"}}` and become an `ApiError` with that `code`. Screens choose their
   words by `code`, never by status number alone.

**Tech note:** in Docker nginx does step 2 and the rewrite is never reached (D38, D50). Compression is switched off in
Next.js (`compress: false`, D49) because its gzip held the whole `/ask` stream back until it ended; nginx compresses
pages instead (`docker/nginx.conf`, with `text/event-stream` left out).

## How Ask works

1. The question goes to `POST /api/v1/ask` with the "Rules in force on" date (`null` means today in India).
2. The answer is a stream of events (`src/lib/ask/sse.ts` reads it): `stage` → `plan` → `results`, or a `message`
   (greeting, out of scope, refused, not found) or an `error`, and always `done` last.
3. `askReducer` (`src/lib/ask/ask-state.ts`) turns the events into the screen's state; `useAsk` runs one stream at a
   time and stops the old one when a new question starts.
4. Each clause names the plan queries that found it by position (`matched_queries: [0, 2]`); the reducer turns the
   positions into the query texts, and `markTerms` marks those words in the clause.
5. The plan's `intent` picks the layout: look up, how to, can I…?, compare, what changed (`result-layouts.tsx`).
6. Too many questions → 429 with `Retry-After`: the screen counts down and blocks asking until then.

**The screen works like a chat (D52):** the question box (`composer.tsx`) stays at the bottom, above the phone tab bar.
Each finished question moves up into a thread, newest at the bottom, and a new question scrolls to the top of the
screen so its clauses fill the space under it. The thread lives in the page only: a reload starts fresh. Enter asks,
Shift+Enter starts a new line (not while a Hindi or other input method is composing a word). The paperclip opens the
file picker, then a dialog (`composer-upload.tsx`) with the title and "In force from" filled in; after the upload a
chip in the box polls the document until it is ready.

A question typed on the marketing page waits in this browser tab only (`sessionStorage`, D42) and is asked right after
signup or login, or straight away when already logged in (D51).

## Folders

```
src/
  app/                 routes only: each page.tsx sets its title and renders one screen
    (site)/            marketing page and legal page: drawn on the server, for search engines
    (auth)/            login, signup
    (app)/             the app: every page needs a login (layout.tsx = the app frame)
    layout.tsx         fonts, metadata, providers; not-found.tsx, error.tsx, robots.ts, sitemap.ts
  components/
    site/ auth/ app/   marketing page, login and signup, app frame and account menu
    ask/ documents/    the Ask screen, documents list, upload, document page, add-version dialog
    account/ users/    account settings and delete, the users list (admins)
    ui/                small pieces used everywhere: field, dialog, toast, pager, status badge, logo
  hooks/               use-me, use-documents (polls while a version is processed), use-logout, browser values
  lib/
    api/               ApiClient, one class per API area (AuthApi, UsersApi, DocumentsApi, AskApi), types
    ask/               stream parser, ask state, word marking
    format.ts files.ts validation.ts   dates in India time, upload checks, form rules
  proxy.ts             app pages without a session cookie go to /login?next=… (D45); /login and /signup with one go
                       into the app (D51)
  styles/              the design system (D43); app.css imports the rest
```

The stylesheet came unchanged from the design prototype; `src/styles/` is now the one to change, and
`docs/design/prototype/` is a frozen snapshot.

## Patterns worth knowing

- **Data:** TanStack Query for everything from the API (D46); query keys live in `src/lib/query-keys.ts`. Only network
  errors and 5xx are retried, at most twice; changes (mutations) are never retried.
- **Browser-only values** (today's date in India, the carried question, screen width) come through
  `useSyncExternalStore` with an empty server value. The server and the first browser render agree, so React never
  sees a mismatch and no date is frozen at build time.
- **Busy buttons use `aria-disabled`, not `disabled`:** a focused button that becomes disabled drops keyboard focus
  to the top of the page. The handler ignores the press instead.
- **Logout, account delete and an ended session open the next page with a full page load:** emptying the cache while a
  screen is still showing makes it fetch again, logged out.
- **Dates:** the API's `effective_to` is the first day a version no longer applies (the next version's start).
  `appliesOn` and `inForce` in `src/lib/format.ts` are the only places that read it.
- **Class names are written whole** (`"badge badge-ready"`, never `"badge-" + status`): Tailwind finds classes by
  reading the source text.
- **Text from documents is rendered as text, never as HTML.** The only `dangerouslySetInnerHTML` are the marketing
  page's JSON-LD, with `<` escaped, and the theme script in `<head>` (a fixed string, no user data).
- **Theme (D53):** `<html data-theme="light|dark">` forces a scheme; no attribute follows the device. A tiny script in
  `<head>` (`THEME_SCRIPT` in `src/lib/theme.ts`) applies the saved choice before the first paint. The switch's thumb
  is placed by CSS from that attribute, not by React, because the server can't see `localStorage` and renders System.

## Next.js 16 differences that bite

- Middleware is now `proxy.ts`; `params` in a page is a Promise (`await params`).
- `error.tsx` gets `retry` (not `reset`), and `error` is `unknown`.
- Turbopack is the default; Tailwind runs through the `@tailwindcss/turbopack` loader (no PostCSS file).
- `next lint` is gone: lint with plain `eslint`.
- Next's own docs for this version are in `node_modules/next/dist/docs/`.

## What is tested

- **Vitest (50 tests):** the stream parser (messages split anywhere, `\r\n`, keep-alive comments, multi-line data,
  unknown events skipped), word marking, the ask state (a stream from start to done, messages and errors, the 429
  block, a new question), the API client (CSRF header, refresh and repeat, requests failing together share one refresh,
  a wrong password doesn't refresh, a refresh the API can't answer isn't a logout, error shapes, network failure vs
  cancel), dates (including the `effective_to`
  rule), file checks, form rules, the safe `next` address, and the theme (head script, `setTheme`, browser bar).
- **In a real browser** (Chromium, against the running API, 2026-12-16): every page in light and dark at 390 and
  1440 px; links; signup with a carried question; the stream arriving event by event; refresh after an expired access
  cookie; an ended session; logout; account delete. Details in F12 of the feature plan.
- **Verification pass** (same day, through the gateway): taken names on signup and account, a real upload to `ready`,
  the duplicate 409, cancel, the add-version dialog, a question answered from version 2 today and version 1 in 2023,
  the admin screens with an admin account, and a real 429 block. Screens in `docs/design/web-screens/`.
- **Result screens without spending budget:** Playwright's `page.route` answers `/api/v1/ask` with a recorded stream
  in the API's format, one per plan (look up, how-to, compare, what changed) and per ending (no match, outside
  insurance, search error, dropped stream). The request never reaches the API. Files: `ask-sim-*.png`.
- **Not tested:** Safari and Firefox, real phones, the upload bar's in-between values, the four plans with the
  planner's real output, the API's `invalid_effective_date` reply, more than one web container, HTTPS.
