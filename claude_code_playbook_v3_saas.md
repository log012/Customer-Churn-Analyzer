# Claude Code Playbook v3 — Stage B: Multi-Tenant SaaS
## FastAPI + PostgreSQL + React, with Auth, Roles & Column Mapper

Same rules as always: one prompt at a time, plan-first every phase, read the
code, checkpoints are non-negotiable. This playbook is longer — expect several
weeks, mostly on the frontend. Commit to git at every phase boundary.

**Non-negotiable security rules (put these in CLAUDE.md and hold the line):**
1. Passwords hashed with argon2 or bcrypt via passlib — never a custom scheme
2. JWT stored in httpOnly, Secure, SameSite cookies — never in localStorage
3. Every data query scoped by business_id through ONE central dependency —
   never manually per endpoint
4. Uploaded files validated for size and type before parsing
5. No secrets in code — everything via environment variables

---

## Step 0 — Repo restructure + CLAUDE.md v3 (do the CLAUDE.md yourself)

New layout (Claude Code will do the moving in Phase 1):

```
churn-app/
├── backend/
│   ├── app/
│   │   ├── api/          # FastAPI routers (thin — call services)
│   │   ├── core/         # config, security, dependencies
│   │   ├── db/           # models, session, Alembic migrations
│   │   ├── services/     # your existing services + new ones
│   │   └── engine/       # your existing src/ — pure pandas, unchanged
│   ├── tests/
│   └── pyproject.toml or requirements.txt
├── frontend/             # React (Vite + TypeScript + Tailwind)
├── streamlit_demo/       # old app, frozen — marketing demo only
└── docker-compose.yml    # postgres + backend + frontend for local dev
```

Add to CLAUDE.md:

```markdown
## Stage B — SaaS
- Backend: FastAPI, SQLAlchemy 2.0, PostgreSQL, Alembic migrations
- Auth: email+password, passlib[argon2], JWT in httpOnly cookies,
  access token (~30 min) + refresh token rotation
- Roles per business: owner (everything), analyst (upload + run analysis),
  viewer (read-only). A user can belong to multiple businesses.
- Tenancy: a get_current_business dependency resolves the user's active
  business and EVERY service call takes business_id from it. No endpoint
  ever trusts a business_id from the client.
- Frontend: React + Vite + TypeScript + Tailwind. Clean, data-dense,
  enterprise dashboard aesthetic. All API calls through one typed client
  with error handling. No business logic in components.
- Column mapper: uploads never assume column names; mapping is guessed,
  user-confirmed, and saved per business as a reusable template.
- The engine/ folder is pure pandas. It must never import FastAPI or
  SQLAlchemy. Tests from v1/v2 must keep passing.
- Every user-facing message stays plain English — users are shop owners.
```

---

## Phase 1 — Restructure + PostgreSQL + migrations

**Prompt 1.1:**
```
Plan first: restructure the repo to the layout in CLAUDE.md (move src/ to
backend/app/engine/, existing services into backend/app/services/, freeze
the Streamlit app into streamlit_demo/). Set up docker-compose with
PostgreSQL 16, a backend service, and volume-persisted data. Configure
SQLAlchemy for PostgreSQL via DATABASE_URL env var, and initialize Alembic
with an initial migration generated from the existing models. Update the
old tests' fixtures to run against a temporary PostgreSQL schema (or keep
SQLite for engine-only tests — propose which and why).
```

**Prompt 1.2:** approve, implement, then:
```
Run docker-compose up, apply migrations, run the full existing test suite,
and run scripts/ingest_demo.py against PostgreSQL. Show me proof all three
work.
```

**✅ Checkpoint:** All v1/v2 tests green on the new structure before ANY new
feature. If the engine tests needed changes beyond import paths, something
leaked — stop and fix.

---

## Phase 2 — Auth tables + core security

**Prompt 2.1:**
```
Plan first: new models + Alembic migration:
- users (id, email unique, password_hash, full_name, is_active, created_at)
- business_users (user_id FK, business_id FK, role enum: owner/analyst/viewer,
  unique on user+business)
- refresh_tokens (id, user_id FK, token_hash, expires_at, revoked_at) for
  refresh rotation
Then core/security.py: password hashing with passlib[argon2], JWT creation/
validation (env-var secret, short-lived access token ~30min, refresh ~14 days),
and cookie settings (httpOnly, Secure, SameSite=lax).
Explain the full login lifecycle to me: register -> login -> authenticated
request -> token expiry -> refresh -> logout, including exactly where each
token lives and why refresh tokens are stored hashed.
```

**Prompt 2.2:** approve, implement, then:
```
Add auth endpoints: POST /auth/register (creates user + their first business,
role=owner), /auth/login, /auth/refresh, /auth/logout, GET /auth/me.
Add dependencies: get_current_user (validates cookie JWT) and
get_current_business (resolves active business + role from business_users;
supports an X-Business-Id header ONLY if the user belongs to that business).
Add require_role(...) dependency for endpoint-level role checks.
Write pytest tests: register/login flow, wrong password, expired token,
refresh rotation (old refresh token stops working), and role denial.
```

**✅ Checkpoint (do not skip):** Ask Claude Code:
```
Walk me through what an attacker can and cannot do if they: (a) steal the
access token, (b) steal the refresh token, (c) get the user's password hash
from a DB dump. What limits the damage in each case?
```
You should be able to re-explain all three answers from memory. This is the
understanding you must have before charging money.

---

## Phase 3 — API layer over existing services

**Prompt 3.1:**
```
Plan first: FastAPI routers, all behind auth + business scoping:
- GET /api/dashboard/latest  (KPIs + chart data from the latest run)
- GET /api/runs, POST /api/runs (trigger analysis; analyst+ role)
- GET /api/runs/{id}/scores  (paginated, filterable by risk level/city)
- GET /api/customers/{id}    (detail: info, transactions, score history,
  plain-English "why this score" breakdown)
- GET /api/history           (runs over time for the trend chart)
- GET /api/report/latest.xlsx (streams the Excel report)
Pydantic response models for everything. Routers stay thin — services do
the work. Every service call receives business_id from get_current_business.
```

**Prompt 3.2:** approve, implement, then:
```
Write THE tenant isolation test: create business A and business B with
separate users and data, authenticate as A, and attempt every single
endpoint against B's resources (B's run id, B's customer id, X-Business-Id
header set to B). Every attempt must return 403 or 404 and leak nothing.
This test must iterate over the route table so a future forgotten endpoint
fails the test by default.
```

**✅ Checkpoint:** Read the isolation test yourself, line by line. This single
test is the difference between a product and a liability. Also open
/docs (FastAPI's auto-generated API docs) and click through every endpoint.

---

## Phase 4 — Column mapper (backend)

**Prompt 4.1:**
```
Plan first: the upload flow becomes three steps:
1. POST /api/uploads (file) -> validate size/type, store temporarily, parse
   headers + first 20 rows, return them with an auto-guessed mapping.
   Guessing: normalize headers (lowercase, strip, remove _/-) and fuzzy-match
   against synonym lists per target field, e.g. order_date: [date, bill date,
   invoice date, order dt, txn date], amount: [total, price, value, net
   amount, grand total], customer_id: [cust id, customer code, phone, mobile].
   Return a confidence level per field.
2. POST /api/uploads/{id}/mapping -> user-confirmed mapping; validate it
   (required fields present, dates parseable in sample, amount numeric after
   cleaning); return per-column validation results, don't ingest yet.
3. POST /api/uploads/{id}/ingest -> apply mapping, rename columns, run the
   existing ingestion service unchanged.
New table column_mappings (business_id, file_kind customers|transactions,
mapping JSON, created_at): on new uploads, if a saved template matches the
headers, auto-apply it and say so in the response.
Also handle: missing optional columns (email/phone/category may not exist),
and a "customer name only, no id" fallback that derives a stable customer key.
```

**Prompt 4.2:** approve, implement, then:
```
Create three fake exports in tests/fixtures that mimic real Indian billing
software: (a) Tally-style with columns like "Party Name, Voucher Date,
Amount", (b) Shopify-style export, (c) a messy hand-made Excel-exported CSV
with extra blank columns and a title row above the headers. Write tests
proving the mapper guesses correctly or fails with a clear, human-readable
validation message. Handle the title-row case (headers not on line 1).
```

**✅ Checkpoint:** The title-row case and the "no customer_id, only names"
case are what real pilot data will throw at you. Verify both by hand.

---

## Phase 5 — React frontend: foundation + auth screens

**Prompt 5.1:**
```
Plan first: scaffold frontend/ with Vite + React + TypeScript + Tailwind.
Foundation before pages:
- A small design system: color tokens (pick a restrained enterprise palette,
  one accent color; risk colors: red/amber/green that pass contrast),
  typography scale, and base components: Button, Card, StatCard, DataTable
  (sortable, paginated), Badge, Modal, Toast, EmptyState, Skeleton loaders.
- A typed API client (fetch wrapper): sends credentials (cookies), handles
  401 by attempting refresh then redirecting to login, surfaces errors as
  toasts in plain English.
- Routing: public (login, register) vs protected (app shell with sidebar:
  Dashboard, Customers, Uploads, History, Settings) and an auth context
  from GET /auth/me.
Design direction: clean, data-dense, calm — think modern analytics tool, lots
of whitespace, no gradients or clutter. Desktop-first, usable on tablet.
```

**Prompt 5.2:** approve, implement foundation + login/register pages, then:
```
Run backend and frontend together. I'll manually test: register, land in the
app shell, refresh the page (must stay logged in), logout, and a wrong
password (must show a friendly error). Fix anything that breaks.
```

**✅ Checkpoint:** Do that manual test yourself in the browser, including
hard-refresh while logged in. Auth that breaks on refresh is the most common
JWT-in-React bug — catch it now.

---

## Phase 6 — Dashboard, Customers, History pages

**Prompt 6.1:**
```
Build the Dashboard page against /api/dashboard/latest:
KPI row (StatCards: customers, High/Med/Low, revenue at risk in ₹ Indian
formatting), risk distribution chart, revenue-at-risk-by-city chart, score
histogram (recharts), and the "Top 20 customers to act on" DataTable with
row click -> customer detail. Skeleton loaders while fetching, EmptyState
when no run exists that links to Uploads. The page must answer "what should
I do today?" in the first screenful.
```

**Prompt 6.2:**
```
Build the Customers page: server-side paginated/filterable table (risk level,
city, search). Customer detail view: profile, score with a visual gauge,
the plain-English "why this score" rule breakdown, purchase history chart,
and score-across-runs sparkline.
```

**Prompt 6.3:**
```
Build the History page titled "Is churn getting better or worse?": runs
table + line chart of High-risk count and revenue at risk over time.
```

**✅ Checkpoint (5-second test, again):** Show the dashboard to a
non-technical person. "What should this shop do next?" — answerable in 5
seconds or iterate. Enterprise-level UX is measured by this, not by how
modern it looks.

---

## Phase 7 — Upload wizard with column mapper (UI)

**Prompt 7.1:**
```
Build the Uploads page as a 3-step wizard matching the backend flow:
Step 1: drag-and-drop upload (customers or transactions), file validation
  feedback.
Step 2: mapping review — a two-column UI: their headers on the left, our
  fields as dropdowns on the right, auto-guesses pre-selected with a
  confidence indicator, live preview of the first 5 rows AFTER mapping,
  inline validation errors ("14 values in 'Bill Date' could not be read as
  dates — example: 'N/A'"). If a saved template matched, show a banner
  "We recognized this format from your last upload" with one-click accept.
Step 3: ingest with progress, then the ingestion summary (rows added,
  duplicates skipped, warnings in plain English) and a "Run analysis now"
  button.
```

**✅ Checkpoint:** Push your three fake exports (Tally-style, Shopify-style,
messy Excel) through the wizard in the browser. A first-time user must be
able to complete the messy one without your help. This wizard IS the
onboarding — polish it more than anything else.

---

## Phase 8 — Roles, team & settings

**Prompt 8.1:**
```
Build Settings: business profile, team management (owner can invite by
email — for now invite = create a user with a temporary password shown once,
proper email invites later), change member roles, remove members. Frontend
hides actions the current role can't perform, AND backend tests prove a
viewer's requests to upload/run/invite are rejected (never trust the UI).
Add an account section: change password (requires current password),
active sessions list with revoke (uses the refresh_tokens table).
```

**✅ Checkpoint:** Create a viewer user in a second browser profile and
genuinely try to misbehave: hit POST /api/runs directly via /docs while
logged in as viewer. Must be rejected server-side.

---

## Phase 9 — Hardening pass

One at a time:

```
Add rate limiting on auth endpoints (e.g. slowapi): login and register
capped per IP; return a friendly message when limited.
```

```
Add security headers and CORS locked to the frontend origin. Review cookie
flags for production (Secure, SameSite). List every env var the app needs
in a .env.example with comments.
```

```
Add structured audit logging: who uploaded, who ran analysis, who invited
whom, login failures — to a simple audit_log table visible to owners in
Settings.
```

```
Dependency and container check: pin versions, run pip-audit / npm audit,
fix anything critical. Add a Makefile or scripts for: dev up, test, lint,
migrate.
```

```
Full test run: engine tests, service tests, auth tests, tenant isolation
test, mapper tests, role tests. Show me the summary. Anything skipped or
flaky gets fixed now.
```

---

## Phase 10 — Deployment

**Prompt 10.1:**
```
Plan first: production deployment for a solo developer on a budget:
- One option A: single VPS with docker-compose (app + postgres + caddy for
  HTTPS), automated nightly pg_dump backups to object storage
- Option B: managed platform (e.g. Railway/Render style) with managed
  PostgreSQL and its backup story
Compare cost, backup safety, and effort honestly, then recommend one for
a first paying pilot in India. Include: how migrations run on deploy, how
env secrets are set, and a 5-line disaster recovery runbook (restore from
last backup).
```

Implement the chosen one. **✅ Checkpoint:** Perform one full restore drill —
take a backup, destroy the local DB, restore it, log in, see your data.
A backup you've never restored is a hope, not a backup.

---

## Phase 11 — Prove it works (your job)

1. Fresh-eyes run: register a brand-new account on the deployed app and go
   from zero to dashboard using only the UI and README. Time it. Over 15
   minutes or any moment of confusion = onboarding bug.
2. Re-run the tenant isolation test against the DEPLOYED environment.
3. Give one pilot user real access (their own login, their real CSV through
   the mapper). Sit with them the first time. Write down every question.
4. Update the Streamlit demo's page to link to the real product.
5. Now — and only now — the pricing conversation: "would you pay ₹X/month?"

---

## Deliberately NOT in this playbook (resist until pilots demand them)
- Email sending infra, password reset flows via email (temporary passwords
  are fine for pilots), WhatsApp alerts, scheduled auto-runs, payments/
  subscriptions, the ML model. Each becomes its own small playbook when a
  real user asks. Scheduled runs + a monthly summary will likely be first —
  wait for the pull.
