"""Resets the database and loads data/raw/*.csv for the default business,
then runs one analysis - so the app always has something to show within
about 30 seconds of a fresh clone. Safe to re-run any time.
"""
import logging
import os

from db.models import Base
from db.session import get_engine, get_session
from services.analysis import run_analysis
from services.businesses import get_or_create_business
from services.ingestion import ingest_csvs


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

    db_path = os.path.join("data", "churn.db")
    if os.path.exists(db_path):
        os.remove(db_path)
        print(f"Removed existing {db_path}")

    os.makedirs("data", exist_ok=True)
    engine = get_engine()
    Base.metadata.create_all(engine)
    print("Database schema created.")

    with get_session(engine) as session:
        business = get_or_create_business(session)
        with open("data/raw/customers.csv", "rb") as customers_file, open(
            "data/raw/transactions.csv", "rb"
        ) as transactions_file:
            summary = ingest_csvs(session, business.id, customers_file, transactions_file)
        print(f"Ingested {summary['customers_out']} customers and {summary['transactions_out']} orders.")

        run = run_analysis(session, business.id, cleaning_log=summary["cleaning_log"])
        print(f"Analysis run {run.id} complete for {business.name} as of {run.analysis_date}.")

    print("\nDemo data ready. Run: streamlit run app/Home.py")


if __name__ == "__main__":
    main()
