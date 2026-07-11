"""Cleans the raw customers/transactions DataFrames: parses mixed-format
dates, converts currency-formatted amounts to numeric, standardizes text
columns, removes duplicates, and separates out orphan transactions.
Every decision is logged with before/after row counts - nothing is
silently dropped or guessed.
"""
import logging
import os

import pandas as pd

logger = logging.getLogger("churn_analyzer")

ORPHAN_TRANSACTIONS_PATH = os.path.join("data", "processed", "orphan_transactions.csv")


def _log(log, level, message):
    """Appends to the returned audit-trail list *and* emits it through the
    logging module, so the same message ends up in both the return value
    (for tests/callers) and output/run.log."""
    log.append(message)
    logger.log(level, message)


def _parse_dates(series):
    """Dates arrive as a mix of YYYY-MM-DD, DD-MM-YYYY and DD/MM/YYYY.
    format='mixed' lets pandas pick a format per-value instead of forcing
    one format on the whole column; dayfirst=True resolves the ambiguous
    DD/MM vs MM/DD cases the way Indian data is written (01/03/2026 = 1
    March, not January 3rd). ISO YYYY-MM-DD values are unambiguous either
    way. errors='coerce' turns anything unparseable into NaT rather than
    raising, so one bad row can't crash the whole pipeline."""
    return pd.to_datetime(series, dayfirst=True, format="mixed", errors="coerce")


def _parse_amount(series):
    """Strip the ₹ symbol, thousands-separator commas, and padding
    whitespace, then convert to float. errors='coerce' turns missing or
    unparseable text into NaN - it does not guess a value."""
    stripped = (
        series.astype(str)
        .str.replace("₹", "", regex=False)
        .str.replace(",", "", regex=False)
        .str.strip()
    )
    return pd.to_numeric(stripped, errors="coerce")


def _standardize_text(series, how):
    """strip() removes padding whitespace; title()/lower() makes casing
    consistent (e.g. ' Mumbai', 'mumbai', 'MUMBAI' -> 'Mumbai')."""
    cleaned = series.astype(str).str.strip()
    return cleaned.str.title() if how == "title" else cleaned.str.lower()


def clean(customers, transactions):
    """Returns (clean_customers, clean_transactions, log) where log is a
    list of plain-English strings describing every action taken, with
    before/after counts."""
    log = []
    customers = customers.copy()
    transactions = transactions.copy()

    # --- exact duplicate rows -------------------------------------------------
    before = len(transactions)
    transactions = transactions.drop_duplicates()
    dropped = before - len(transactions)
    _log(
        log, logging.WARNING if dropped else logging.INFO,
        f"Dropped {dropped} exact duplicate transaction rows ({before} -> {len(transactions)})",
    )

    before = len(customers)
    customers = customers.drop_duplicates()
    dropped = before - len(customers)
    _log(
        log, logging.WARNING if dropped else logging.INFO,
        f"Dropped {dropped} exact duplicate customer rows ({before} -> {len(customers)})",
    )

    # --- standardize text columns ---------------------------------------------
    customers["city"] = _standardize_text(customers["city"], "title")
    customers["plan"] = _standardize_text(customers["plan"], "title")
    transactions["category"] = _standardize_text(transactions["category"], "lower")
    transactions["status"] = _standardize_text(transactions["status"], "lower")
    _log(log, logging.INFO, "Standardized city/plan to Title Case and category/status to lower case")

    # --- dates ------------------------------------------------------------------
    customers["signup_date"] = _parse_dates(customers["signup_date"])
    transactions["order_date"] = _parse_dates(transactions["order_date"])
    bad_signup = customers["signup_date"].isna().sum()
    bad_order = transactions["order_date"].isna().sum()
    _log(
        log, logging.WARNING if (bad_signup or bad_order) else logging.INFO,
        f"Parsed signup_date ({bad_signup} unparseable -> NaT) and order_date ({bad_order} unparseable -> NaT)",
    )

    # --- amounts ------------------------------------------------------------------
    transactions["amount"] = _parse_amount(transactions["amount"])
    missing_amount = transactions["amount"].isna().sum()
    _log(
        log, logging.WARNING if missing_amount else logging.INFO,
        f"Converted amount to numeric; {missing_amount} transactions have no usable "
        "amount - kept in the data (they still count as a customer visit for "
        "recency/frequency) but excluded from every monetary total downstream",
    )

    # --- duplicate customer_id (same id, name differs only by casing) --------
    before = len(customers)
    dup_id_count = customers["customer_id"].duplicated().sum()
    # notna().sum(axis=1) on email/phone counts how many of those two fields
    # are filled in for that row - a simple "completeness" score so that when
    # two rows share a customer_id we keep whichever has more real data.
    completeness = customers[["email", "phone"]].notna().sum(axis=1)
    customers = (
        customers.assign(_completeness=completeness)
        # stable mergesort preserves original row order among ties, so the
        # first-seen row wins when completeness is equal too.
        .sort_values("_completeness", ascending=False, kind="mergesort")
        .drop_duplicates(subset="customer_id", keep="first")
        .drop(columns="_completeness")
        .sort_index()
    )
    _log(
        log, logging.WARNING if dup_id_count else logging.INFO,
        f"Resolved {dup_id_count} duplicate customer_ids (kept the more complete "
        f"row per id) ({before} -> {len(customers)} customers)",
    )

    # --- orphan transactions: no matching customer_id -------------------------
    before = len(transactions)
    orphan_mask = ~transactions["customer_id"].isin(customers["customer_id"])
    orphans = transactions[orphan_mask]
    transactions = transactions[~orphan_mask]
    if len(orphans) > 0:
        os.makedirs(os.path.dirname(ORPHAN_TRANSACTIONS_PATH), exist_ok=True)
        orphans.to_csv(ORPHAN_TRANSACTIONS_PATH, index=False)
    _log(
        log, logging.WARNING if len(orphans) else logging.INFO,
        f"Removed {len(orphans)} orphan transactions (customer_id not found in "
        f"customers.csv) from the working set ({before} -> {len(transactions)}); "
        f"saved to {ORPHAN_TRANSACTIONS_PATH} for audit rather than discarding them",
    )

    # Refunds/cancellations are intentionally left in clean_transactions - the
    # 'status' column lets downstream code filter to status == 'completed'
    # for revenue math without losing the full order history.

    return customers, transactions, log


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    from app.engine.data_loader import load_data

    raw_customers, raw_transactions = load_data("data/raw")
    clean_customers, clean_transactions, cleaning_log = clean(raw_customers, raw_transactions)

    os.makedirs("data/processed", exist_ok=True)
    clean_customers.to_csv("data/processed/cleaned_customers.csv", index=False)
    clean_transactions.to_csv("data/processed/cleaned_transactions.csv", index=False)
    logger.info("Saved %d customers and %d transactions to data/processed/", len(clean_customers), len(clean_transactions))
