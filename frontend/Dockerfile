# Multi-stage: builds the React app, then serves it (and reverse-proxies
# the API) from Caddy - this file is what produces the compose stack's
# "caddy" service, so "app + postgres + caddy" stays a true 3-service
# topology instead of needing a 4th static-file container.
FROM node:22-slim AS build

WORKDIR /app

COPY package.json package-lock.json ./
RUN npm ci

COPY . .

# Must be an explicit empty string, not merely unset - src/lib/api.ts's
# `?? "http://localhost:8000"` fallback only triggers on undefined/null.
# Baking in "" means every API call is a same-origin relative path,
# handled by Caddy below with zero CORS needed in production.
ARG VITE_API_BASE_URL=""
ENV VITE_API_BASE_URL=$VITE_API_BASE_URL
RUN npm run build

FROM caddy:2-alpine
COPY --from=build /app/dist /srv
COPY Caddyfile /etc/caddy/Caddyfile
