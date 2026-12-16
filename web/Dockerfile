# syntax=docker/dockerfile:1
# The web app (D50): Next.js's standalone server. docker-compose.yaml builds it from web/ and runs it behind the
# nginx gateway, which also routes /api/ to the API.

# --- build: install the locked packages and build the app ------------------------------------------
FROM node:24.22-alpine AS build
WORKDIR /app
# NEXT_OUTPUT: build the standalone server (next.config.ts)
ENV NEXT_TELEMETRY_DISABLED=1 NEXT_OUTPUT=standalone

# Packages first: this layer is reused until package-lock.json changes, not on every code change.
COPY package.json package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci

COPY . .
# Written into the build, so they are build arguments, not runtime settings:
#   NEXT_PUBLIC_SITE_URL   the site's public address (canonical links, sitemap, social previews)
#   CLAIMWISE_API_ORIGIN   where Next.js forwards /api/v1; behind nginx a request never gets that far (D38)
ARG NEXT_PUBLIC_SITE_URL=http://localhost:8080
ARG CLAIMWISE_API_ORIGIN=http://api:8000
RUN npm run build

# --- runtime: only the standalone server and the built files, as a non-root user ----------------------
FROM node:24.22-alpine
WORKDIR /app
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 PORT=3000 HOSTNAME=0.0.0.0
# server.js serves .next/static itself once it is copied next to it. (There is no public/ folder: the icon is
# src/app/icon.svg. If one is added, copy it to ./public here too.)
COPY --from=build --chown=node:node /app/.next/standalone ./
COPY --from=build --chown=node:node /app/.next/static ./.next/static
USER node
EXPOSE 3000
CMD ["node", "server.js"]
