"""Ingests data/raw/*.csv for a demo business, twice in a row, to prove
re-ingestion is idempotent (second run adds zero duplicate rows).
"""
import logging

from app.db.models import Customer, Transaction
from app.db.session import get_session
from app.services.businesses import get_or_create_business
from app.services.ingestion import ingest_csvs


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

    with get_session() as session:
        business = get_or_create_business(session, "Demo Business")

        for run_number in (1, 2):
            with open("data/raw/customers.csv", "rb") as customers_file, open(
                "data/raw/transactions.csv", "rb"
            ) as transactions_file:
                summary = ingest_csvs(session, business.id, customers_file, transactions_file)

            customers_count = session.query(Customer).filter_by(business_id=business.id).count()
            transactions_count = session.query(Transaction).filter_by(business_id=business.id).count()

            print(f"\n=== Run {run_number} ===")
            print(f"Table counts -> customers: {customers_count}, transactions: {transactions_count}")
            print(f"Ingestion summary: {summary}")


if __name__ == "__main__":
    main()
