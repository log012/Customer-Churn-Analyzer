import pytest

from app.db.models import Customer, Transaction
from app.services.ingestion import ingest_csvs
from app.engine.errors import PipelineInputError
from tests.conftest import make_csv, make_customers_csv, make_transactions_csv

CUSTOMER_ROWS = [
    ["C1", "Asha Patel", "Mumbai", "2024-01-05", "a@x.com", "111", "Basic"],
    ["C2", "Ravi Shah", "Surat", "2023-06-15", "b@x.com", "222", "Premium"],
]
TRANSACTION_ROWS = [
    ["T1", "C1", "2024-02-01", "500", "grocery", "completed"],
    ["T2", "C1", "2024-02-15", "300", "grocery", "cancelled"],
    ["T3", "C2", "2024-03-01", "-200", "fashion", "completed"],  # negative but "completed"
    ["T4", "C2", "2024-03-10", "400", "fashion", "refunded"],
    ["T5", "C2", "2024-03-20", "", "fashion", "completed"],  # missing amount
]


def _ingest(session, business_id, customer_rows=CUSTOMER_ROWS, transaction_rows=TRANSACTION_ROWS):
    return ingest_csvs(
        session, business_id, make_customers_csv(customer_rows), make_transactions_csv(transaction_rows)
    )


def test_ingest_creates_customers_and_transactions(session, business):
    summary = _ingest(session, business.id)

    assert summary["customers_out"] == 2
    assert summary["transactions_out"] == 5
    assert session.query(Customer).filter_by(business_id=business.id).count() == 2
    assert session.query(Transaction).filter_by(business_id=business.id).count() == 5


def test_reingesting_same_file_is_idempotent(session, business):
    _ingest(session, business.id)
    _ingest(session, business.id)  # fresh buffers, identical content

    assert session.query(Customer).filter_by(business_id=business.id).count() == 2
    assert session.query(Transaction).filter_by(business_id=business.id).count() == 5


def test_reingesting_updates_changed_fields(session, business):
    _ingest(session, business.id)

    updated_customers = [
        ["C1", "Asha Patel", "Mumbai", "2024-01-05", "new-email@x.com", "111", "Basic"],
        ["C2", "Ravi Shah", "Surat", "2023-06-15", "b@x.com", "222", "Premium"],
    ]
    _ingest(session, business.id, customer_rows=updated_customers)

    customer = session.query(Customer).filter_by(business_id=business.id, source_customer_id="C1").one()
    assert customer.email == "new-email@x.com"
    assert session.query(Customer).filter_by(business_id=business.id).count() == 2  # still 2, not 4


def test_is_revenue_logic(session, business):
    _ingest(session, business.id)

    by_source_id = {
        t.source_transaction_id: t
        for t in session.query(Transaction).filter_by(business_id=business.id).all()
    }

    assert by_source_id["T1"].is_revenue is True  # completed, positive amount
    assert by_source_id["T2"].is_revenue is False  # cancelled
    assert by_source_id["T3"].is_revenue is False  # completed but negative amount
    assert by_source_id["T4"].is_revenue is False  # refunded
    assert by_source_id["T5"].is_revenue is False  # completed but missing amount


def test_summary_flags_negative_completed_amount(session, business):
    summary = _ingest(session, business.id)
    assert summary["negative_completed_amount"] == 1  # T3


def test_missing_required_column_raises_plain_error(session, business):
    broken_transactions = make_csv(
        [["T1", "C1", "2024-02-01", "500", "grocery", "completed"]],
        ["transaction_id", "customer_id", "order_date", "amt", "category", "status"],  # "amt" not "amount"
    )

    with pytest.raises(PipelineInputError, match="amount"):
        ingest_csvs(session, business.id, make_customers_csv(CUSTOMER_ROWS), broken_transactions)

    assert session.query(Transaction).filter_by(business_id=business.id).count() == 0


def test_empty_file_raises_plain_error(session, business):
    empty_customers = make_csv([], ["customer_id", "name", "city", "signup_date", "email", "phone", "plan"])

    with pytest.raises(PipelineInputError, match="no data rows"):
        ingest_csvs(session, business.id, empty_customers, make_transactions_csv(TRANSACTION_ROWS))
