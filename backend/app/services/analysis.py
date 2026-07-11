"""DB -> engine -> scores -> DB. Loads a business's data out of the DB into
plain DataFrames, hands them to the unchanged app/engine, then snapshots
the results back into analysis_runs / risk_scores.
"""
import json

import pandas as pd
from sqlalchemy import select

from app import engine as engine_pkg
from app.db.models import AnalysisRun, Customer, RiskScore, Transaction
from app.engine import analyzer, features
from app.engine.report import _suggest_action


def _load_business_data(session, business_id, analysis_date):
    """Aliases the DB's own primary keys as customer_id/transaction_id so
    the DataFrames slot into features.build_features() with zero renaming -
    the engine only ever uses those columns as join/count keys, never as
    meaningful values.

    Also restricts both tables to `<= analysis_date`: features.py's
    total_orders/total_spend/etc. aggregate over whatever rows they're
    given, with no date filtering of their own (only the rolling-90-day
    figures are window-aware). Backdating analysis_date is exactly how the
    History page simulates "what would this run have shown 3 months ago" -
    without this filter, that simulated past run would see transactions and
    even customers (by signup_date) that hadn't happened yet, which isn't a
    real historical snapshot at all.
    """
    analysis_date = analysis_date.date()  # Date columns need a real date, not a Timestamp

    customers_stmt = select(
        Customer.id.label("customer_id"), Customer.name, Customer.city, Customer.plan, Customer.signup_date
    ).where(Customer.business_id == business_id, Customer.signup_date <= analysis_date)
    customers_df = pd.read_sql(customers_stmt, session.bind)
    customers_df["signup_date"] = pd.to_datetime(customers_df["signup_date"])

    transactions_stmt = select(
        Transaction.id.label("transaction_id"),
        Transaction.customer_id,
        Transaction.order_date,
        Transaction.amount,
        Transaction.category,
        Transaction.status,
    ).where(Transaction.business_id == business_id, Transaction.order_date <= analysis_date)
    transactions_df = pd.read_sql(transactions_stmt, session.bind)
    transactions_df["order_date"] = pd.to_datetime(transactions_df["order_date"])

    return customers_df, transactions_df


def run_analysis(session, business_id, analysis_date=None, cleaning_log=None):
    """Runs the engine and stores a snapshot as a new analysis_runs +
    risk_scores rows, in one transaction: either the whole run lands, or
    (on any error) a run row is written with status='failed' and no
    risk_scores at all - never a half-written run.

    cleaning_log is optional: it only has something to record when this
    call immediately follows an ingestion (the Upload page passes it
    through) - cleaning itself happens in services.ingestion, not here,
    since analysis reads already-cleaned data straight from the DB.
    """
    analysis_date = pd.Timestamp.now().normalize() if analysis_date is None else pd.Timestamp(analysis_date)

    try:
        customers_df, transactions_df = _load_business_data(session, business_id, analysis_date)
        feature_table = features.build_features(customers_df, transactions_df, analysis_date=analysis_date)
        scored = analyzer.score_risk(feature_table)

        run = AnalysisRun(
            business_id=business_id,
            analysis_date=analysis_date.date(),
            engine_version=engine_pkg.__version__,
            customers_count=len(customers_df),
            transactions_count=len(transactions_df),
            cleaning_log=json.dumps(cleaning_log or []),
            status="running",
        )
        session.add(run)
        session.flush()  # assigns run.id without committing yet

        # iterrows() (not itertuples()) because _suggest_action expects a
        # Series with row["column"] access, matching how app.engine.report
        # already calls it (scored.apply(_suggest_action, axis=1)).
        risk_score_rows = [
            RiskScore(
                run_id=run.id,
                customer_id=int(row["customer_id"]),
                risk_score=int(row["risk_score"]),
                risk_level=str(row["risk_level"]),
                recency_days=None if pd.isna(row["recency_days"]) else float(row["recency_days"]),
                frequency_90d=int(row["frequency_90d"]),
                total_spend=float(row["total_spend"]),
                spend_trend=float(row["spend_trend"]),
                frequency_trend=float(row["frequency_trend"]),
                refund_rate=float(row["refund_rate"]),
                suggested_action=_suggest_action(row),
            )
            for _, row in scored.iterrows()
        ]
        session.bulk_save_objects(risk_score_rows)
        run.status = "complete"
        session.commit()
        return run
    except Exception as exc:
        session.rollback()
        failed_run = AnalysisRun(
            business_id=business_id,
            analysis_date=analysis_date.date(),
            engine_version=engine_pkg.__version__,
            customers_count=0,
            transactions_count=0,
            cleaning_log=json.dumps(cleaning_log or []),
            status="failed",
            error_message=str(exc),
        )
        session.add(failed_run)
        session.commit()
        raise
