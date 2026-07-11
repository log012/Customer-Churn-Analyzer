"""Exercises the upsert against real PostgreSQL - the one place a dialect
difference could hide from the fast SQLite-backed tests in
test_ingestion.py (see app/services/ingestion.py's `_insert` dialect
switch). Skipped automatically if Postgres isn't reachable.
"""
from app.db.models import Customer, Transaction
from app.services.businesses import get_or_create_business
from app.services.ingestion import ingest_csvs
from tests.conftest import make_customers_csv, make_transactions_csv

CUSTOMER_ROWS = [
    ["C1", "Asha Patel", "Mumbai", "2024-01-05", "a@x.com", "111", "Basic"],
    ["C2", "Ravi Shah", "Surat", "2023-06-15", "b@x.com", "222", "Premium"],
]
TRANSACTION_ROWS = [
    ["T1", "C1", "2024-02-01", "500", "grocery", "completed"],
    ["T2", "C2", "2024-03-01", "-200", "fashion", "completed"],
]


def test_upsert_is_idempotent_against_postgres(postgres_session):
    business = get_or_create_business(postgres_session, "Test Business (postgres)")

    for _ in range(2):
        ingest_csvs(
            postgres_session, business.id, make_customers_csv(CUSTOMER_ROWS), make_transactions_csv(TRANSACTION_ROWS)
        )

    assert postgres_session.query(Customer).filter_by(business_id=business.id).count() == 2
    assert postgres_session.query(Transaction).filter_by(business_id=business.id).count() == 2
