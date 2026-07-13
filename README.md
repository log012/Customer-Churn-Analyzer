# Customer Churn Analyzer

Finds which of your customers are at risk of leaving (churning). Under active
development as a multi-tenant SaaS (backend: FastAPI + PostgreSQL, frontend:
React - both coming online phase by phase). Two things work today:

- A **frozen demo web app** (Streamlit) - a quick, self-contained way to see
  the product.
- A **command-line tool** that produces an Excel report from two CSVs.

## Frozen Demo (`streamlit_demo/`)

Upload your two CSVs in a browser, see a dashboard, and drill into any
customer - no command line needed after setup. This is a snapshot, kept
around as a lightweight demo; new features land in the real backend/frontend
instead.

**[Add a screenshot of the Dashboard page here]**
**[Add a screenshot of the Upload page here]**
**[Add a screenshot of a customer detail view here]**

### Install and run

```
pip install -r streamlit_demo/requirements.txt
streamlit run streamlit_demo/Home.py
```

Then open the browser tab Streamlit points you to. Go to **Upload**, choose
your customer list and order history CSVs, click **Ingest**, then **Run
analysis now**. It keeps its own small SQLite database at
`streamlit_demo/data/churn.db`, separate from the real backend below - to
back it up, copy that file; to start fresh, delete it.

## Backend (`backend/`) - the real, evolving product

Requires [Docker Desktop](https://www.docker.com/products/docker-desktop/)
for PostgreSQL.

```
docker compose up -d              # starts PostgreSQL (repo root)
cd backend
pip install -r requirements.txt
cp .env.example .env              # defaults already match docker-compose
alembic upgrade head               # creates the database schema
```

Try it with the sample data:

```
python -m scripts.demo_mode        # clears the DB and loads data/raw/*.csv
```

Right now the backend is engine + services + DB only (auth and a real API
are coming in later phases) - use the CLI tool below, or the scripts in
`backend/scripts/`, to exercise it.

## Command-Line Tool

Run one command and get an Excel file back - this is the original pipeline,
unchanged, and always available regardless of what else is in progress.

## What it does

1. Reads your customer list and order history.
2. Cleans up messy data automatically (weird date formats, currency symbols,
   duplicate rows, typos in city/plan names) and tells you exactly what it
   changed.
3. Works out, per customer, how recently they ordered, how often, how much
   they spend, whether their spending is going up or down, and how many
   refunds they've asked for.
4. Gives every customer a Risk Score from 0 (very safe) to 10 (very much at
   risk of leaving), and a simple Low / Medium / High label.
5. Produces `backend/output/at_risk_customers.xlsx` - open it in Excel -
   plus two charts in `backend/output/charts/`.

## What CSV files it needs

Put two files in `backend/data/raw/`:

**customers.csv** - one row per customer, with these columns:
`customer_id, name, city, signup_date, email, phone, plan`

**transactions.csv** - one row per order, with these columns:
`transaction_id, customer_id, order_date, amount, category, status`

Dates can be in any common format (`2024-01-05`, `05/01/2024`, `05-01-2024`).
Amounts can have a ₹ symbol or extra spaces - they'll be cleaned up
automatically. `status` should be `completed`, `cancelled`, or `refunded`.

You don't need to clean the files yourself first - just drop in what you
have.

## How to run it

Install the requirements once:

```
pip install -r backend/requirements.txt
```

Then, from `backend/`:

```
python main.py
```

This reads from `data/raw/`, writes the report to `output/`, and measures
"how recent" using today's date. To use different folders or a different
reference date:

```
python main.py --input data/raw --output output --analysis-date 2026-07-01
```

Run `python main.py --help` to see all options.

If a file is missing, empty, or has the wrong columns, the tool will stop
and tell you exactly what's wrong instead of crashing with a technical error.
A detailed log of every run is saved to `output/run.log`.

## How to read the report

Open `at_risk_customers.xlsx`. It has two tabs:

- **Summary** - how many customers are Low/Medium/High risk, and how much
  revenue is tied up in your High-risk customers (their spend over the last
  6 months) - this is money you stand to lose if they leave.
- **High Risk** - the actual list of at-risk customers, sorted by how much
  they've spent with you, along with a suggested next step for each one
  (e.g. "Win-back offer" for someone who hasn't ordered in months).

The two charts in `charts/` show the same risk breakdown and which cities
have the most revenue at risk, if you want a quick visual for a meeting.

## Running the tests

From `backend/`:

```
pytest
```

Most tests use a temporary SQLite file and need nothing running. One test
(`test_ingestion_postgres.py`) exercises the real PostgreSQL-specific upsert
path and is skipped automatically if `docker compose up -d` isn't running.

## Deployment

See `docs/deployment.md` for the production deployment options and
recommendation, and `docs/runbook.md` if you need to restore from a backup
right now.
