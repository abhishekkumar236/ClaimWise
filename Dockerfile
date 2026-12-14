# syntax=docker/dockerfile:1
# One image for the API, the ingestion worker and migrations; compose.yaml picks the command for each.

# --- build: install the locked dependencies and the app into /app/.venv -------------------------
FROM python:3.13-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.13.7 /uv /bin/uv
# Compile .pyc now (faster start); copy files out of the uv cache (it is a separate mount); use the image's Python.
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=0
WORKDIR /app

# Dependencies first: this layer is reused until uv.lock or pyproject.toml change, not on every code change.
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-dev --no-install-project

COPY pyproject.toml uv.lock README.md ./
COPY src ./src
# --no-editable: the app is installed into the venv, so the runtime image needs no source folder.
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-editable

# --- runtime: the venv, migrations and a non-root user --------------------------------------------
FROM python:3.13-slim
RUN useradd --create-home --uid 1000 app
WORKDIR /app
COPY --from=build --chown=app:app /app/.venv /app/.venv
COPY alembic.ini ./
COPY migrations ./migrations
# Uploads go to ./data (LocalStorage). A new named volume mounted here takes this folder's owner, so `app` can write.
RUN mkdir data && chown app:app data
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1
USER app
EXPOSE 8000
# The API. --proxy-headers: trust X-Forwarded-For/Proto from the nginx gateway (the API has no published port).
CMD ["uvicorn", "claimwise.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", \
     "--proxy-headers", "--forwarded-allow-ips", "*"]
