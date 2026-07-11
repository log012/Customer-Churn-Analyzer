"""Loads the raw customers/transactions CSVs and prints a data quality
report (row counts, duplicates, missing values, orphan transactions,
unparseable amounts). Performs no cleaning - diagnostics only.
"""
import logging
import os

import pandas as pd

from app.engine.errors import PipelineInputError

logger = logging.getLogger("churn_analyzer")

REQUIRED_CUSTOMER_COLUMNS = {"customer_id", "name", "city", "signup_date", "email", "phone", "plan"}
REQUIRED_TRANSACTION_COLUMNS = {"transaction_id", "customer_id", "order_date", "amount", "category", "status"}


def _read_csv(path, required_columns):
    if not os.path.isfile(path):
        raise PipelineInputError(
            f"Could not find '{path}'. Make sure your CSV files are in that folder and named "
            "'customers.csv' and 'transactions.csv'."
        )
    try:
        df = pd.read_csv(path)
    except pd.errors.EmptyDataError:
        raise PipelineInputError(f"'{path}' is empty. It needs a header row plus at least one data row.")

    if df.empty:
        raise PipelineInputError(f"'{path}' has a header row but no data rows.")

    missing_columns = required_columns - set(df.columns)
    if missing_columns:
        raise PipelineInputError(
            f"'{path}' is missing required column(s): {sorted(missing_columns)}. "
            f"Expected columns: {sorted(required_columns)}."
        )
    return df


def load_data(raw_dir):
    """Read customers.csv and transactions.csv from raw_dir, unmodified.
    Raises PipelineInputError with a plain-English message if a file is
    missing, empty, or lacks a required column."""
    customers = _read_csv(os.path.join(raw_dir, "customers.csv"), REQUIRED_CUSTOMER_COLUMNS)
    transactions = _read_csv(os.path.join(raw_dir, "transactions.csv"), REQUIRED_TRANSACTION_COLUMNS)
    return customers, transactions


def _unparseable_amount_count(transactions):
    """Amounts arrive as text like '₹1,234.50' or '  2053.49 '. Strip the
    currency symbol/commas/whitespace, then let pandas try to convert each
    value to a number - anything it can't convert becomes NaN, and
    to_numeric's errors='coerce' means it won't stop or raise."""
    stripped = (
        transactions["amount"]
        .astype(str)
        .str.replace("₹", "", regex=False)
        .str.replace(",", "", regex=False)
        .str.strip()
    )
    numeric = pd.to_numeric(stripped, errors="coerce")
    # A value was already missing (NaN) vs. present-but-unparseable are two
    # different problems, so only count genuinely unparseable text here.
    was_missing = transactions["amount"].isna()
    return int((numeric.isna() & ~was_missing).sum())


def quality_report(customers, transactions):
    """Log a DATA QUALITY REPORT. Read-only: never modifies the data."""
    logger.info("=" * 60)
    logger.info("DATA QUALITY REPORT")
    logger.info("=" * 60)
    logger.info("customers.csv: %d rows", len(customers))
    logger.info("transactions.csv: %d rows", len(transactions))

    # .duplicated() flags every row that is an exact repeat of an earlier
    # row (all columns identical); .sum() counts the True values.
    dup_customer_rows = customers.duplicated().sum()
    dup_transaction_rows = transactions.duplicated().sum()
    logger.warning("Exact duplicate customer rows: %d", dup_customer_rows) if dup_customer_rows else logger.info("Exact duplicate customer rows: 0")
    logger.warning("Exact duplicate transaction rows: %d", dup_transaction_rows) if dup_transaction_rows else logger.info("Exact duplicate transaction rows: 0")

    # duplicated(subset=...) checks just that one column, so this catches
    # the same customer_id appearing twice even if other fields differ.
    dup_customer_ids = customers["customer_id"].duplicated().sum()
    dup_transaction_ids = transactions["transaction_id"].duplicated().sum()
    logger.warning("Duplicate customer_ids: %d", dup_customer_ids) if dup_customer_ids else logger.info("Duplicate customer_ids: 0")
    logger.warning("Duplicate transaction_ids: %d", dup_transaction_ids) if dup_transaction_ids else logger.info("Duplicate transaction_ids: 0")

    # isna() marks each missing cell True/False; summing a column of
    # booleans counts how many are True, per column.
    for label, df in [("customers", customers), ("transactions", transactions)]:
        missing = df.isna().sum()
        for column, count in missing.items():
            if count:
                logger.warning("Missing values in %s.%s: %d", label, column, count)
        if not missing.any():
            logger.info("No missing values in %s", label)

    # isin() checks each transaction's customer_id against the full set of
    # known customer_ids; ~ negates it, so this is "customer_id NOT found
    # in customers.csv" - i.e. an orphan transaction with no owner.
    orphan_mask = ~transactions["customer_id"].isin(customers["customer_id"])
    if orphan_mask.sum():
        logger.warning("Orphan transactions (customer_id not in customers.csv): %d", orphan_mask.sum())
    else:
        logger.info("Orphan transactions: 0")

    unparseable = _unparseable_amount_count(transactions)
    if unparseable:
        logger.warning("Transaction amounts that fail numeric conversion: %d", unparseable)
    else:
        logger.info("Transaction amounts that fail numeric conversion: 0")

    logger.info("=" * 60)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    c, t = load_data("data/raw")
    quality_report(c, t)
