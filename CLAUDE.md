# Customer Churn Analyzer

A tool for small businesses to identify customers at risk of churning.

## Structure
- data/raw/ - input CSVs (customers.csv, transactions.csv) - never modify
- src/ - pipeline modules (loader, cleaner, features, analyzer, report)
- output/ - Excel reports and charts

## Rules
- Python 3 + pandas. Keep functions small and testable.
- Never silently drop or guess data - log every cleaning decision
- Dates come in mixed formats; amounts may contain ₹, spaces, or be missing
- I am learning pandas: add short comments explaining non-obvious pandas operations
- After writing any module, explain the key decisions to me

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