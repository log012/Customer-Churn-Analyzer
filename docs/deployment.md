# Deployment

Everything in this doc is verified locally against the artifacts in this
repo (`backend/Dockerfile`, `frontend/Dockerfile`, `docker-compose.prod.yml`,
`backend/scripts/backup.sh`/`restore.sh`) - the same files a real VPS would
run, unchanged. See `docs/runbook.md` for the disaster recovery steps.

## Topology

One domain. Caddy owns TLS and routing:

| Path | Goes to |
|---|---|
| `/api/*`, `/auth/*`, `/health` | the `backend` container (FastAPI) |
| everything else | the built React SPA, with an `index.html` fallback |

The `index.html` fallback matters because the frontend uses
`react-router-dom`'s `BrowserRouter` - a hard refresh on e.g. `/dashboard`
isn't a real file on disk, so the static server has to serve `index.html`
for any path it doesn't otherwise recognize and let client-side routing
take over.

Frontend and backend sharing one origin (rather than two subdomains) is
deliberate: auth here is httpOnly cookies (see `backend/app/core/security.py`),
and same-origin means the browser sends them with zero CORS configuration
needed in production. `CORS_ORIGINS` still matters for local dev (where
Vite's dev server and the API run on different ports), but in production it's
mostly a formality.

`frontend/Dockerfile` is the file that actually produces the `caddy` compose
service (see below) - it builds the React app in one stage and copies the
result into a `caddy:2-alpine` image in a second stage, so "app + postgres +
caddy" stays a true 3-service stack instead of needing a 4th static-file
container.

## Option A: single VPS (docker-compose: postgres + backend + Caddy) + nightly `pg_dump` to object storage

**Cost**: a small VPS is ~$6-10/month (e.g. DigitalOcean's BLR1 - Bangalore -
region gives real India latency for a first pilot's users, rather than a US/EU
region). Off-site backup storage (Backblaze B2 or DigitalOcean Spaces) costs
pennies a month for a few hundred MB of dumps. A domain is roughly ₹700-900/year.
All-in: roughly ₹800-1000/month, flat and predictable.

**Backup safety**: fully self-owned. A cron job runs `backend/scripts/backup.sh`
nightly, producing a `pg_dump`; the (currently disabled-by-default, see the
script) off-site copy step should point at a *different* provider/region than
the VPS itself, so losing the VPS doesn't also take the backups with it. The
real risk here is silent failure - a cron job that stops running without
anyone noticing. Mitigate with a free ping to a service like healthchecks.io
at the end of the backup script (not wired up yet - flagged here as the
concrete next step, not fabricated).

**Effort**: you own OS patching, Docker/Postgres upgrades, the firewall
(`ufw`), and uptime monitoring. Caddy automates TLS certificate issuance and
renewal for free, which removes what used to be the most annoying part of
running your own box. Real but bounded ops load for one small server.

## Option B: managed platform (Railway/Render-style) + managed PostgreSQL

**Cost**: realistically $15-25/month for an always-on API plus a managed
Postgres plan - more than Option A, and billed in USD (forex markup on an
Indian card). Neither Railway nor Render currently offer an India region, so
there's added latency for India-based pilot users versus a Bangalore VPS.

**Backup safety**: varies meaningfully by platform - don't treat them as
interchangeable. Render's managed Postgres includes automated backups and
point-in-time recovery on its paid tiers; Railway's story has historically
been closer to "you still set up your own backup mechanism," similar in
spirit to Option A but without owning the VPS underneath it.

**Effort**: lowest ops burden by far - push to git, the platform builds and
deploys automatically, TLS and the server itself need no attention. The
tradeoff is less control and real platform lock-in.

## Recommendation

**Option A** - a DigitalOcean droplet in BLR1, with Backblaze B2 for
off-site backup storage.

Reasoning: this is the cheapest and most predictable INR-equivalent cost,
it gives real India latency for a first pilot's actual users, and - the
detail that matters most for a solo developer - **this phase's Docker
artifacts are the entire deployment**. There's no separate
platform-specific configuration to build and maintain in parallel; the
exact `backend/Dockerfile` and `docker-compose.prod.yml` in this repo are
what runs on the VPS.

The honest caveat: you own patching and monitoring that a managed platform
would otherwise handle. Mitigate cheaply - `unattended-upgrades` for
security patches, a free UptimeRobot check against `/health`, and the
healthchecks.io ping mentioned above for the backup cron job. If ops load
(not cost) ever becomes the actual binding constraint, Option B - Render
specifically, given its stronger backup story - is a fallback that reuses
these same Docker images unchanged.

## Migrations on deploy

One answer, true for either option: `backend/docker-entrypoint.sh` runs
`alembic upgrade head` and then execs `uvicorn`, on every container start.
There's no separate manual migration step to forget - every deploy (a
`docker compose up -d --build`, or a platform's own redeploy trigger) brings
the schema forward automatically before the app starts serving traffic.

## Env secrets

**Option A**: a `.env.production` file (gitignored, `chmod 600`) lives next
to `docker-compose.prod.yml` on the VPS, wired into each service via
`env_file:`. Changing a secret means editing that file over `ssh` and
running `docker compose -f docker-compose.prod.yml up -d` again to pick it
up.

Important: `env_file:` only sets each *container's* runtime environment -
it does NOT make those values available for Compose's own `${VAR}`
substitution inside the YAML file itself (Compose only auto-loads a file
literally named `.env` for that). This repo's compose file needs real
substitution in exactly one place - the `caddy` service's
`VITE_API_BASE_URL` build arg, and the `HTTP_PORT`/`HTTPS_PORT` port
mappings - so always pass `--env-file .env.production` explicitly on
`docker compose ... up`/`build` commands:
```sh
docker compose --env-file .env.production -f docker-compose.prod.yml up -d --build
```
(`exec`/`restart`/etc. against an already-running stack don't need the
flag - only commands that build images or otherwise need Compose-level
variable substitution do.)

**Option B**: the platform's own Variables/Environment UI, using the exact
same variable names as `.env.production.example` in this repo, so the
values are copy-paste regardless of which option is chosen.

## Running the local restore drill

See `docs/runbook.md` for the disaster-recovery steps themselves. To stand
up the whole stack locally first (no real domain or cloud account needed):

```sh
cp .env.production.example .env.production
# edit .env.production: DOMAIN=http://localhost, HTTP_PORT=8080, COOKIE_SECURE=false
docker compose --env-file .env.production -f docker-compose.prod.yml up -d --build
```

`DOMAIN=http://localhost` (the explicit `http://` scheme matters) tells
Caddy to skip its automatic-HTTPS/ACME logic entirely, so this runs as
plain HTTP on `http://localhost:8080` with no real certificate involved.
Flip `DOMAIN` to a real hostname and drop the port overrides for an actual
deployment, and Caddy issues a real Let's Encrypt certificate automatically.
