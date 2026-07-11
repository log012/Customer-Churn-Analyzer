"""CSV -> validated -> cleaned -> DB. The only new logic here is is_revenue
and the DB upsert; the actual data-quality checks and cleaning are the
existing app/engine, untouched.
"""
import logging

import pandas as pd
from sqlalchemy import select

from app.db.models import Customer, Transaction
from app.engine import cleaner, data_loader
from app.engine.errors import PipelineInputError

logger = logging.getLogger("churn_analyzer")

UPSERT_BATCH_SIZE = 400  # keeps (rows * columns) comfortably under SQLite's bound-variable limit


def _insert(session, table):
    """Postgres (prod, via docker-compose) and SQLite (tests, the frozen
    streamlit_demo) use different dialect modules for an upsert-capable
    INSERT, but both expose the identical
    `.on_conflict_do_update(index_elements=..., set_=...)` call once you
    have the right one - so this is the one line that needs to know which
    DB it's talking to, not the upsert logic itself."""
    dialect = session.bind.dialect.name
    if dialect == "postgresql":
        from sqlalchemy.dialects.postgresql import insert as pg_insert

        return pg_insert(table)
    from sqlalchemy.dialects.sqlite import insert as sqlite_insert

    return sqlite_insert(table)


def _chunks(rows, size):
    for start in range(0, len(rows), size):
        yield rows[start : start + size]


def _read_and_validate(file, required_columns, label):
    """Same checks as src.data_loader._read_csv, adapted for an uploaded
    file-like object instead of a path on disk (Streamlit's uploader gives
    us a buffer, not a filename we could stat)."""
    try:
        df = pd.read_csv(file)
    except pd.errors.EmptyDataError:
        raise PipelineInputError(f"The {label} file is empty. It needs a header row plus at least one data row.")

    if df.empty:
        raise PipelineInputError(f"The {label} file has a header row but no data rows.")

    missing = required_columns - set(df.columns)
    if missing:
        raise PipelineInputError(
            f"The {label} file is missing required column(s): {sorted(missing)}. "
            f"Expected columns: {sorted(required_columns)}."
        )
    return df


def _none_if_nan(value):
    return None if pd.isna(value) else value


def _upsert_customers(session, business_id, clean_customers):
    """Insert-or-update by (business_id, source_customer_id) - re-uploading
    the same customers.csv updates existing rows instead of duplicating
    them. Returns {source_customer_id: db_id} for wiring up transactions."""
    rows = [
        {
            "business_id": business_id,
            "source_customer_id": row.customer_id,
            "name": row.name,
            "city": row.city,
            "plan": row.plan,
            "signup_date": row.signup_date.date(),
            "email": _none_if_nan(row.email),
            "phone": _none_if_nan(row.phone),
        }
        for row in clean_customers.itertuples(index=False)
    ]
    for batch in _chunks(rows, UPSERT_BATCH_SIZE):
        stmt = _insert(session, Customer).values(batch)
        stmt = stmt.on_conflict_do_update(
            index_elements=["business_id", "source_customer_id"],
            set_={
                "name": stmt.excluded.name,
                "city": stmt.excluded.city,
                "plan": stmt.excluded.plan,
                "signup_date": stmt.excluded.signup_date,
                "email": stmt.excluded.email,
                "phone": stmt.excluded.phone,
            },
        )
        session.execute(stmt)
    session.commit()

    id_rows = session.execute(
        select(Customer.source_customer_id, Customer.id).where(Customer.business_id == business_id)
    ).all()
    return dict(id_rows)


def _upsert_transactions(session, business_id, clean_transactions, customer_id_by_source_id):
    rows = [
        {
            "business_id": business_id,
            "customer_id": customer_id_by_source_id[row.customer_id],
            "source_transaction_id": row.transaction_id,
            "order_date": row.order_date.date(),
            "amount": _none_if_nan(row.amount),
            "category": row.category,
            "status": row.status,
            "is_revenue": bool(row.is_revenue),
        }
        for row in clean_transactions.itertuples(index=False)
    ]
    for batch in _chunks(rows, UPSERT_BATCH_SIZE):
        stmt = _insert(session, Transaction).values(batch)
        stmt = stmt.on_conflict_do_update(
            index_elements=["business_id", "source_transaction_id"],
            set_={
                "customer_id": stmt.excluded.customer_id,
                "order_date": stmt.excluded.order_date,
                "amount": stmt.excluded.amount,
                "category": stmt.excluded.category,
                "status": stmt.excluded.status,
                "is_revenue": stmt.excluded.is_revenue,
            },
        )
        session.execute(stmt)
    session.commit()


def ingest_csvs(session, business_id, customers_file, transactions_file):
    """Returns a summary dict (rows in/out, duplicates, orphans, warnings)
    for the Upload page to display. Never modifies anything in app/engine."""
    customers_raw = _read_and_validate(customers_file, data_loader.REQUIRED_CUSTOMER_COLUMNS, "customers.csv")
    transactions_raw = _read_and_validate(
        transactions_file, data_loader.REQUIRED_TRANSACTION_COLUMNS, "transactions.csv"
    )

    data_loader.quality_report(customers_raw, transactions_raw)

    # Raw-data diagnostics, computed the same way data_loader.quality_report
    # does - captured here (not parsed back out of the cleaning log strings)
    # so the summary dict stays robust to log-wording changes.
    duplicate_transaction_rows = int(transactions_raw.duplicated().sum())
    duplicate_customer_ids = int(customers_raw["customer_id"].duplicated().sum())
    orphan_transactions = int((~transactions_raw["customer_id"].isin(customers_raw["customer_id"])).sum())
    missing_amount = int(transactions_raw["amount"].isna().sum())

    clean_customers, clean_transactions, cleaning_log = cleaner.clean(customers_raw, transactions_raw)

    # is_revenue: false for refunds/cancellations, missing amounts (nothing
    # to count), and negative amounts - true only for a real, positive,
    # completed sale.
    clean_transactions = clean_transactions.copy()
    clean_transactions["is_revenue"] = ~(
        clean_transactions["status"].isin(["cancelled", "refunded"])
        | clean_transactions["amount"].isna()
        | (clean_transactions["amount"] < 0)
    )
    # A "completed" order with a negative amount is the surprising case
    # (found during the CLI build) - worth its own count, not just folded
    # silently into is_revenue=false.
    negative_completed = int(
        ((clean_transactions["status"] == "completed") & (clean_transactions["amount"] < 0)).sum()
    )
    if negative_completed:
        logger.warning("%d 'completed' transactions have a negative amount", negative_completed)

    customer_id_by_source_id = _upsert_customers(session, business_id, clean_customers)
    _upsert_transactions(session, business_id, clean_transactions, customer_id_by_source_id)

    return {
        "customers_in": len(customers_raw),
        "customers_out": len(clean_customers),
        "transactions_in": len(transactions_raw),
        "transactions_out": len(clean_transactions),
        "duplicate_transaction_rows": duplicate_transaction_rows,
        "duplicate_customer_ids": duplicate_customer_ids,
        "orphan_transactions": orphan_transactions,
        "missing_amount": missing_amount,
        "negative_completed_amount": negative_completed,
        "cleaning_log": cleaning_log,
    }
