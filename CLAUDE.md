# Customer Churn Analyzer

A tool for small businesses to identify customers at risk of churning.

## Structure
- `backend/` - the Python backend; all backend commands run with `backend/`
  as the working directory
  - `backend/data/raw/` - input CSVs (customers.csv, transactions.csv) - never modify
  - `backend/app/engine/` - pure pandas pipeline (loader, cleaner, features,
    analyzer, report) - pandas in, pandas out, never touches the DB
  - `backend/app/db/` - SQLAlchemy models + session
  - `backend/app/services/` - all code that touches the database (ingestion,
    analysis runs, queries)
  - `backend/app/api/`, `backend/app/core/` - FastAPI routers + auth/config
    (Stage B, added from Phase 2 onward)
  - `backend/alembic/` - migrations (the one source of schema truth - no more
    ad hoc `create_db.py`)
  - `backend/tests/`, `backend/scripts/`, `backend/output/`
- `streamlit_demo/` - the frozen Stage A app, marketing demo only. Its own
  self-contained SQLite DB, decoupled from the backend's Postgres - do not
  wire it back up to the real backend DB.
- `frontend/` - React (Stage B, from Phase 5 onward)
- `docker-compose.yml` - PostgreSQL for local dev

## Rules
- Python 3 + pandas. Keep functions small and testable.
- Never silently drop or guess data - log every cleaning decision
- Dates come in mixed formats; amounts may contain ₹, spaces, or be missing
- I am learning pandas: add short comments explaining non-obvious pandas operations
- After writing any module, explain the key decisions to me

## Web App (Stage A) - frozen, see streamlit_demo/
- UI: Streamlit multi-page app
- DB: SQLite via SQLAlchemy 2.0 (ORM)
- Multi-tenant from day one: every table links to a business_id,
  even though we only have one business for now
- Currency: INR. Non-technical end users: every error must be plain English.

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

**Non-negotiable security rules:**
1. Passwords hashed with argon2 or bcrypt via passlib — never a custom scheme
2. JWT stored in httpOnly, Secure, SameSite cookies — never in localStorage
3. Every data query scoped by business_id through ONE central dependency —
   never manually per endpoint
4. Uploaded files validated for size and type before parsing
5. No secrets in code — everything via environment variables (backend/.env,
   gitignored; backend/.env.example documents what's needed)