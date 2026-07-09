# Claude Code Playbook v2 — Churn Analyzer Web App (Stage A)

Goal: turn your CLI pipeline into a web app a shop owner can use.
Stack: **Streamlit + SQLite + SQLAlchemy**, reusing your existing `src/` engine.

Same rules as v1: one prompt at a time, plan-first for every phase, read the
code after every step, checkpoints are non-negotiable.

**The architecture rule that makes Stage B cheap later:**
your engine (`cleaner`, `features`, `analyzer`) stays *pure* — functions take
DataFrames in and return DataFrames out, no database code inside them. All
database reads/writes live in a new `services/` layer. When you move to
FastAPI + React later, you replace the UI and keep everything else.

---

## Step 0 — Update CLAUDE.md (do this yourself)

Add this section to your existing CLAUDE.md:

```markdown
## Web App (Stage A)
- UI: Streamlit multi-page app in app/
- DB: SQLite via SQLAlchemy 2.0 (ORM), models in db/models.py
  - Use a DATABASE_URL config so we can switch to PostgreSQL later
- New layer: services/ — all code that touches the database
  (ingestion, analysis runs, queries for the UI)
- HARD RULE: src/ engine functions stay pure pandas (DataFrame in,
  DataFrame out). No SQLAlchemy imports inside src/.
- Every analysis is stored as a run in analysis_runs so history/trends work
- Multi-tenant from day one: every table links to a business_id,
  even though we only have one business for now
- Currency: INR. Non-technical end users: every error must be plain English.
```

---

## Phase 1 — Database schema

**Prompt 1.1:**
```
Plan first, no code: design SQLAlchemy 2.0 models in db/models.py for:
- businesses (id, name, created_at)
- customers (id, business_id FK, source_customer_id like "C0184", name, city,
  plan, signup_date, email, phone; unique constraint on
  business_id + source_customer_id)
- transactions (id, business_id FK, customer FK, source_transaction_id,
  order_date, amount, category, status, is_revenue boolean set during
  ingestion — false for refunds/cancelled/negative amounts;
  unique on business_id + source_transaction_id)
- analysis_runs (id, business_id FK, run_at, analysis_date, engine_version,
  row counts, cleaning log stored as JSON text, status)
- risk_scores (id, run_id FK, customer FK, risk_score, risk_level,
  recency_days, frequency_90d, total_spend, spend_trend, frequency_trend,
  refund_rate, suggested_action)
Also plan db/session.py (engine + session factory reading DATABASE_URL,
default sqlite:///data/churn.db) and a create_db.py init script.
Explain your FK and index choices.
```

Review the plan — especially check that `risk_scores` stores a snapshot of the
features (it must, so history stays truthful even after data changes). Then:

**Prompt 1.2:**
```
Implement it, run create_db.py, and show me the resulting schema
(sqlite3 .schema output or SQLAlchemy metadata summary).
```

**✅ Checkpoint:** Ask Claude Code:
```
Why does risk_scores duplicate feature values that could be recomputed from
transactions? Explain the snapshot-vs-recompute tradeoff.
```
If you can explain this to yourself afterwards, the schema is yours.

---

## Phase 2 — Ingestion service (CSV → validated → cleaned → DB)

**Prompt 2.1:**
```
Plan first: services/ingestion.py with a function
ingest_csvs(business_id, customers_file, transactions_file) that:
1. Runs the existing data_loader quality checks on the uploaded files
2. Runs the existing cleaner (unchanged, pure pandas)
3. Sets is_revenue: false for refunded/cancelled status OR negative amount,
   and logs a warning count for negative "completed" orders
4. Upserts customers and transactions into the DB (re-uploading the same
   file must NOT create duplicates — use the source_id unique constraints)
5. Returns an ingestion summary dict (rows in/out, duplicates skipped,
   orphans, warnings) for the UI to display
Do not modify anything in src/. Show me how upsert will work in SQLite.
```

**Prompt 2.2:** approve, implement, then:
```
Write a small script scripts/ingest_demo.py that ingests data/raw/*.csv
for a demo business. Run it TWICE and prove the second run inserts
zero duplicate rows. Show table counts after each run.
```

**✅ Checkpoint:** Open the DB yourself (`sqlite3 data/churn.db` or a VS Code
SQLite extension). Run `SELECT COUNT(*) FROM transactions;` and
`SELECT status, is_revenue, COUNT(*) FROM transactions GROUP BY 1,2;`
Verify the is_revenue logic matches what we decided about negative amounts.

---

## Phase 3 — Analysis service (DB → engine → scores → DB)

**Prompt 3.1:**
```
Plan first: services/analysis.py with run_analysis(business_id,
analysis_date=None) that:
1. Loads that business's transactions and customers from the DB into
   DataFrames (pd.read_sql)
2. Calls the existing features.py and analyzer.py unchanged
3. Creates an analysis_runs row, bulk-inserts risk_scores, marks run complete
4. Wraps everything so a failed run is marked status='failed' with the error
   message stored, never leaving half-written scores (use a transaction)
Also add services/queries.py with read functions the UI will need:
latest_run(business_id), run_history(business_id),
scores_for_run(run_id) as a DataFrame, customer_detail(customer_id)
returning info + their transactions + their score history across runs.
```

**Prompt 3.2:** approve, implement, then:
```
Run an analysis on the demo business, then run it again with
analysis_date set 3 months earlier. Show me run_history output — I should
see two runs with different risk distributions.
```

**✅ Checkpoint:** Two runs in the table, different distributions, and
`scores_for_run` returns your recalibrated numbers (High risk should be near
the ~130–160 range we established, not 5). If recalibration from the last
review isn't done yet, do it now — don't build UI on top of a wrong score.

---

## Phase 4 — Streamlit app: skeleton + upload page

**Prompt 4.1:**
```
Plan first: a Streamlit multi-page app:
app/Home.py plus pages/1_Upload.py, 2_Dashboard.py, 3_Customers.py,
4_History.py. Shared helpers in app/ui_common.py (DB session, business
selector stub, INR formatting like ₹1,23,456 in Indian digit grouping).
Home explains the product in plain language and shows whether data exists.
```

**Prompt 4.2:** approve, implement skeleton, then:
```
Build the Upload page: two file uploaders (customers.csv, transactions.csv),
an "Ingest" button that calls services/ingestion.py, a progress spinner,
then display the ingestion summary as friendly cards — including warnings
(orphans, negative completed amounts) in plain English with counts.
Add a "Run analysis now" button that calls run_analysis and links to the
Dashboard when done. Handle bad files gracefully: wrong columns or empty
files must show a clear message, never a stack trace.
```

**✅ Checkpoint:** Upload your messy CSVs through the browser. Then upload a
deliberately broken file (rename a column). Both experiences should make
sense to someone who's never seen Python.

---

## Phase 5 — Dashboard page

**Prompt 5.1:**
```
Build the Dashboard page from the latest run:
- Top KPI row: total customers, High/Medium/Low counts, revenue at risk
  (use the fixed definition: avg monthly revenue spend of High-risk customers
  x 6 months, is_revenue rows only)
- Charts: risk distribution, revenue at risk by city, and score histogram
- A "Top 20 customers to act on" table: name, city, risk score, recency,
  historical monthly spend, suggested action — sorted by money at stake
- A download button that generates the existing Excel report on the fly
If no run exists, show a friendly empty state pointing to Upload.
```

**✅ Checkpoint (the 5-second test):** Show the dashboard to someone
non-technical — family works. Ask what the business should do next. If they
can't answer from the screen in 5 seconds, iterate on layout with Claude Code
before adding anything new.

---

## Phase 6 — Customer drill-down + History

**Prompt 6.1:**
```
Build the Customers page: searchable/filterable table of all customers
(filter by risk level, city, plan). Clicking/selecting a customer shows a
detail view: their info, score gauge, why they scored what they scored
(each rule that fired, in words), their purchase history chart over time,
and their risk score across past runs.
```

**Prompt 6.2:**
```
Build the History page from run_history: a table of all runs
(date, customers analyzed, High/Med/Low, revenue at risk) and a line chart
of High-risk count and revenue at risk over runs. This is the "is churn
getting better or worse" page — make that question the page title.
```

**✅ Checkpoint:** The "why they scored what they scored" explanation is your
product's trust feature. Verify it by hand for 2 customers against the
scoring config — if the words don't match the math, fix it now.

---

## Phase 7 — Hardening & polish

One at a time:

```
Add a demo mode: a script that resets the DB and loads the sample data, so I
can always demo the product in 30 seconds. Document it in the README.
```

```
Add pytest tests for services/ingestion.py (idempotent re-upload, is_revenue
logic, broken-file handling) and services/analysis.py (run recorded,
failed run marked failed) using a temporary SQLite database fixture.
Run all tests including the old ones and show results.
```

```
Review every user-facing message in the app as a non-technical shop owner.
List any jargon (DataFrame, ingestion, orphan, null) and replace it with
plain language.
```

```
Update README.md: what the product does, screenshots placeholders, how to
install and run (pip install -r requirements.txt; streamlit run app/Home.py),
where the database file lives and how to back it up (copy the .db file),
and a one-line note that hosted multi-user deployment is planned.
```

---

## Phase 8 — Prove it works (your job)

1. Delete `data/churn.db`, run demo mode, and click through the entire app
   as a first-time user. Note every moment of confusion.
2. Re-upload the same CSVs — confirm zero duplicates and that a new analysis
   run appears in History.
3. Check the revenue-at-risk number against a hand calculation for 2–3
   High-risk customers.
4. Commit to git at every phase boundary if you haven't been. Push to GitHub.
5. Then the real step: show it to one actual shop owner and write down what
   they ask for. That list — not this playbook — is your Stage B spec.

---

## What carries into Stage B (FastAPI + React + PostgreSQL)

- db/models.py → unchanged (swap DATABASE_URL to PostgreSQL)
- services/ → becomes the code your FastAPI endpoints call
- src/ engine → unchanged, again
- Streamlit pages → replaced by React, but every page you built defines
  exactly what API endpoints you need
- New in Stage B: user accounts + auth, per-business data isolation enforced
  in every query, hosted deployment, backups. Do not charge money before
  auth and isolation are done and tested.
