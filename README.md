# ClaimWise

A backend for questions about Indian insurance documents (policies, claims, regulations). Users sign up and upload PDF,
DOCX or HTML files. A background worker splits each file into chunks, embeds them and stores them in Qdrant for search.
Users ask questions on `POST /ask` and get the matching passages back as a stream of events.

Built with FastAPI, PostgreSQL, Qdrant, Redis, OpenRouter (embeddings) and a chat model (Gemini or OpenRouter, D36),
managed with uv.

## How it fits together

```
                                    ┌─► web (Next.js): the website and app pages
 browser ──► gateway (nginx, :8080) ──► api × N ──► PostgreSQL ◄── worker × N ──► OpenRouter (embeddings)
                                          │          users, login    │    └─────► Qdrant (chunks + vectors)
                                          │          sessions,       │
                                          │          documents       │
                                          ├──► uploads volume ◄──────┘
                                          │    (the API saves files, the workers read them)
                                          └──► for questions: chat model (Gemini), OpenRouter (embeddings), Qdrant,
                                               Redis (strikes, blocks, a 60-second cache)
```

1. The **API** handles signup, login and uploads. It saves each file to the uploads folder and adds a `queued` row to
   the `documents` table.
2. A **worker** claims the row, reads the file, splits it into chunks, embeds them through OpenRouter and saves them
   in Qdrant. Then it marks the row `ready`, or `failed` with a reason.
3. The **gateway** (nginx) is the single entry point. It sends `/api/`, `/docs` and `/health` to the API, spreading
   requests over all API copies, and every other address to the **web app** (Next.js, `web/`).
4. On **`POST /ask`** the API checks the question, asks the chat model for a search plan, searches Qdrant and streams
   the passages it found (section 6).

## Requirements

- Docker with Compose v2.
- For running on your machine without Docker: [uv](https://docs.astral.sh/uv/) 0.13.7 or newer (it installs Python
  3.13 itself).

## 1. Set up (once)

1. Create `.env` from the example and fill it in:
   ```
   cp .env.example .env
   ```
   - `JWT_SECRET`: 32+ random characters. Generate one with
     `uv run python -c "import secrets; print(secrets.token_urlsafe(64))"`.
   - `OPENROUTER_API_KEY`: your OpenRouter key, used for embeddings.
   - `CHAT_PROVIDER` and `CHAT_MODEL`: who runs the chat model that labels and plans questions. The default is
     `gemini` with `gemini-3.1-flash-lite`; it needs `GEMINI_API_KEY`, a free key from aistudio.google.com. With
     `openrouter`, the OpenRouter key is used and the model must support structured outputs. The app doesn't start if
     the chosen provider's key is missing.
   - `POSTGRES_PASSWORD`: letters, digits, `-` and `_` only, because it is also put into a database URL. Use the same
     value in `DATABASE_URL`.
   - Keep `localhost` in `DATABASE_URL` and `QDRANT_URL`. That is right when the app runs on your machine; inside
     Docker, `compose.yaml` replaces them with the service names.
2. Start PostgreSQL, Qdrant and Redis (from the project folder; `--env-file .env` gives Redis its password):
   ```
   docker compose --env-file .env -f docker/docker-compose.infra.yml up -d
   ```
   PostgreSQL listens on `localhost:5433`, Qdrant on `localhost:6333`, Redis on `localhost:6381` (this machine
   only). They keep running when you stop the app.

## 2. Run in Docker

All commands run from the project folder.

| What | Command |
|---|---|
| Build and start (1 API, 1 worker) | `docker compose up -d --build` |
| Start with several copies | `docker compose up -d --scale api=3 --scale worker=4` |
| Change the number of copies while running | the same command with new numbers |
| See what runs | `docker compose ps` |
| Follow the logs | `docker compose logs -f api worker` |
| Stop only the workers | `docker compose stop worker` |
| Start them again | `docker compose start worker` |
| Stop and remove the app (keeps uploads and data) | `docker compose down` |
| After changing code | `docker compose up -d --build` (add the same `--scale` options) |
| Make a user an admin | `docker compose exec api claimwise-admin promote <username>` |
| Make an admin a normal user | `docker compose exec api claimwise-admin demote <username>` |

The website and app are at **http://localhost:8080**, the API at **http://localhost:8080/api/v1**, the interactive docs at **http://localhost:8080/docs**, and a health
check at http://localhost:8080/health.

What happens on `up`:
1. `migrate` runs `alembic upgrade head` once and exits (it does nothing when the database is up to date).
2. Then the `api` and `worker` copies start. Each API copy has a health check.
3. The gateway starts when the API copies are healthy.

### Scaling

- **API copies** keep no state of their own: login lives in cookies and signed tokens, and data lives in PostgreSQL. So
  any copy can serve any request. The gateway looks up the copies again every 10 seconds, so new ones get traffic
  within about 10 seconds. When copies are removed, a GET that hits one is retried on another copy. A POST, PATCH or
  DELETE caught in that moment can fail once with 502.
- **Worker copies** take jobs with `SELECT … FOR UPDATE SKIP LOCKED`, so two workers never take the same document.
  If a worker dies mid-job, the job's lease runs out (`JOB_LEASE_SECONDS`, 10 minutes) and another worker takes it.
- **Workers share the CPUs.** Each worker starts a pool sized `WORKER_CPU_PERCENT` (default 50%) of the CPUs Docker
  can use, so 4 workers at 50% start 2× more processes than there are CPUs. With N workers on one machine, set
  `WORKER_CPU_PERCENT` to about `100 / N` in `.env`.
- **Embedding limits:** every worker runs `WORKER_CONCURRENCY` documents and `EMBEDDING_CONCURRENCY` embedding requests
  at once. More workers mean more requests per minute to OpenRouter; the free model has rate limits.
- **One machine only, for now.** Uploads are in a Docker volume on this machine. Running copies on several machines
  needs shared file storage (for example S3), which isn't built yet.
- **Stopping a worker** lets it finish the jobs in progress, for up to 60 seconds. After that Docker stops it, and the
  job is retried after its lease runs out.

## 3. Run on your machine (development)

```
uv sync                          # install everything, including dev tools
uv run alembic upgrade head      # create or update the tables
uv run claimwise                 # API on http://localhost:8000, reloads on code changes
uv run claimwise-worker          # in a second terminal
uv run claimwise-admin promote <username>
```

**Don't mix the two ways of running.** On your machine, uploads go to the `./data` folder; in Docker, they go to the
`uploads` volume. A worker in Docker can't see a file uploaded through `uv run claimwise`, and the other way round, so
the job would fail. Run either both on your machine or both in Docker. Both use the same database.

## 4. Tests and checks

PostgreSQL, Qdrant and Redis must be running (step 1.2). The tests use a separate database, `claimwise_test`, a new
Qdrant collection per test and Redis database 15, so they never touch the app's data. They never call OpenRouter or
Gemini: fakes stand in for them.

```
uv run pytest -q
uv run mypy src tests evals
uv run ruff check src tests evals
```

`uv run python evals/gate_eval.py` sends the 100 questions in `evals/gate_cases.jsonl` to the real chat model and
writes the result to `evals/results/` (about 100 requests; see design section 17 for the last run).

## 5. Using the API

Every path starts with `/api/v1`.

| Method, path | Who |
|---|---|
| `POST /auth/signup`, `POST /auth/login` | anyone; sets the login cookies |
| `POST /auth/refresh`, `POST /auth/logout` | anyone with a session |
| `GET /auth/me` | logged in |
| `GET /users`, `GET /users/{id}` | admins |
| `PATCH /users/{id}`, `DELETE /users/{id}` | the account itself |
| `POST /documents` (multipart: `file` at most 20 MB, `title?`, `effective_from?`, `shared?`): a new document, the file as version 1 | logged in; `shared=true` admins only |
| `POST /documents/{id}/versions` (multipart: `file`, `effective_from?`): the next version; it must start after the newest | your own document, or admins for shared ones |
| `GET /documents?offset=&limit=` (max 50): shared documents and your own, newest first | logged in |
| `GET /documents/{id}`: the document with its versions and their processing status | shared, or your own (else 404) |
| `POST /ask` (JSON, section 6): searches shared documents and your own, answers as a stream of events | logged in |

**Login uses cookies.** Login sets three cookies: `access_token` (15 minutes), `refresh_token` (30 days) and
`csrf_token`.
1. Send requests with cookies included (`credentials: "include"` in `fetch`).
2. For every `POST`, `PUT`, `PATCH` and `DELETE`, copy the `csrf_token` cookie's value into the `X-CSRF-Token` header.
   Without it, the answer is `403 csrf_failed`. Signup and login don't need it.
3. A `401` means the access token has expired. Call `POST /auth/refresh` once, then repeat the request; if refresh
   also gives `401`, show the login page.

Errors look like `{"detail": {"code": "…", "message": "…"}}`. The `code` never changes, so clients can rely on it.

> The interactive docs at `/docs` don't send the `X-CSRF-Token` header. Once you're logged in there, changing requests
> get `403`. Use curl, Postman or the web app for those.

## 6. Asking a question

Send `POST /api/v1/ask` with a JSON body. Only `question` is needed:

| Field | Default | Meaning |
|---|---|---|
| `question` | | at most 2000 characters after cleaning |
| `as_of` | today in India | the date the rules should be in force, `YYYY-MM-DD` |
| `mode` | `hybrid` | `hybrid`, `dense` (meaning only) or `keyword` |
| `variations`, `subqueries`, `step_back` | `true` | parts of the search plan, switchable to compare results |
| `limit` | 10 | passages in the answer, 1 to 30 |

The answer is a stream of Server-Sent Events (`text/event-stream`), in this order:

1. Progress: `stage` `{"stage": "planning"}`, `plan` (what will be searched), `stage` `{"stage": "searching"}`. A
   question that needs no search stops earlier; a plain "hello" gets no progress events at all.
2. One of: `results` (the passages, grouped), `message` (a greeting, an off-topic or refused question, or nothing
   found), or `error` (`search_unavailable` or `internal_error`).
3. Always `done` last, with the outcome: `results`, `reply`, `not_found`, `refused` or `error`.

Asking the same question again within 60 seconds replays the stored events. A user who sends 5 refused questions
within 10 minutes gets `429 temporarily_blocked` for 15 minutes, with a `Retry-After` header. Errors before the
stream starts are normal HTTP errors: `401`, `403 csrf_failed`, `422` (bad body), `429`.

In a browser, read the stream with `fetch` (not `EventSource`, which can only send GET) and split it on blank lines.
Full details: [docs/r1-design.md](docs/r1-design.md), section 12.

## Troubleshooting

| Problem | Fix |
|---|---|
| `network claimwise declared as external, but could not be found` | Start PostgreSQL and Qdrant first (step 1.2). |
| Port 8080 is already in use | Change `"8080:80"` under `gateway` in `compose.yaml`. |
| `migrate` exits with an error | `docker compose logs migrate`. Usually the database isn't running or `POSTGRES_*` in `.env` is wrong. |
| A document stays `queued` | No worker is running: `docker compose ps`, then `docker compose logs worker`. |
| A worker exits once on its very first start | Two workers can try to create the Qdrant collection at the same moment; Docker restarts the one that lost, and it finds the collection already there. |
