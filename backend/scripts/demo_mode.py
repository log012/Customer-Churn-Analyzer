"""Clears the backend's database (any business, cascades to everything via
ON DELETE CASCADE) and reloads data/raw/*.csv for a fresh demo business, then
runs one analysis. Assumes the schema already exists - run `alembic upgrade
head` first. Safe to re-run any time.

Deleting-by-cascade rather than dropping/recreating files is what makes this
work identically against SQLite or Postgres.
"""
import logging

from sqlalchemy import delete

from app.db.models import Business
from app.db.session import get_engine, get_session
from app.services.analysis import run_analysis
from app.services.businesses import get_or_create_business
from app.services.ingestion import ingest_csvs


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

    engine = get_engine()
    with get_session(engine) as session:
        session.execute(delete(Business))
        session.commit()
        print("Cleared existing data.")

        business = get_or_create_business(session)
        with open("data/raw/customers.csv", "rb") as customers_file, open(
            "data/raw/transactions.csv", "rb"
        ) as transactions_file:
            summary = ingest_csvs(session, business.id, customers_file, transactions_file)
        print(f"Ingested {summary['customers_out']} customers and {summary['transactions_out']} orders.")

        run = run_analysis(session, business.id, cleaning_log=summary["cleaning_log"])
        print(f"Analysis run {run.id} complete for {business.name} as of {run.analysis_date}.")


if __name__ == "__main__":
    main()
