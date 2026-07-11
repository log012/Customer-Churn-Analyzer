"""Read-only queries the UI needs. Every function takes `session` explicitly
(see services/analysis.py's docstring on why) and returns either an ORM
object or a plain DataFrame - never raw SQL rows.
"""
import pandas as pd
from sqlalchemy import select

from app.db.models import AnalysisRun, Customer, RiskScore, Transaction

REVENUE_PROJECTION_MONTHS = 6
AVG_DAYS_PER_MONTH = 30.44


def latest_run(session, business_id):
    """Most recent *completed* run - a failed run shouldn't be presented to
    the user as "the current numbers"."""
    return session.execute(
        select(AnalysisRun)
        .where(AnalysisRun.business_id == business_id, AnalysisRun.status == "complete")
        .order_by(AnalysisRun.run_at.desc())
    ).scalars().first()


def run_history(session, business_id):
    """One row per run (any status) with a Low/Medium/High customer count
    each - the History page's trend table/chart."""
    runs_df = pd.read_sql(
        select(
            AnalysisRun.id.label("run_id"),
            AnalysisRun.run_at,
            AnalysisRun.analysis_date,
            AnalysisRun.status,
        )
        .where(AnalysisRun.business_id == business_id)
        .order_by(AnalysisRun.run_at),
        session.bind,
    )

    scores_df = pd.read_sql(
        select(RiskScore.run_id, RiskScore.risk_level)
        .join(AnalysisRun, RiskScore.run_id == AnalysisRun.id)
        .where(AnalysisRun.business_id == business_id),
        session.bind,
    )

    if scores_df.empty:
        for level in ("Low", "Medium", "High"):
            runs_df[level] = 0
        return runs_df

    # crosstab: one row per run_id, one column per risk_level, cell = count
    # - the standard pandas way to turn "long" rows into a per-run summary.
    counts = pd.crosstab(scores_df["run_id"], scores_df["risk_level"])
    for level in ("Low", "Medium", "High"):
        if level not in counts.columns:
            counts[level] = 0

    history = runs_df.merge(counts[["Low", "Medium", "High"]], on="run_id", how="left")
    history[["Low", "Medium", "High"]] = history[["Low", "Medium", "High"]].fillna(0).astype(int)
    return history


def scores_for_run(session, run_id):
    """Customer info + their score for one run, in the exact column names
    src.report.export() already expects - so this DataFrame can be handed
    straight to it for the Dashboard's Excel download, unmodified."""
    stmt = (
        select(
            Customer.id.label("customer_id"),
            Customer.name,
            Customer.city,
            Customer.plan,
            RiskScore.risk_score,
            RiskScore.risk_level,
            RiskScore.recency_days,
            RiskScore.frequency_90d,
            RiskScore.total_spend,
            RiskScore.spend_trend,
            RiskScore.frequency_trend,
            RiskScore.refund_rate,
            RiskScore.suggested_action,
        )
        .join(RiskScore, RiskScore.customer_id == Customer.id)
        .where(RiskScore.run_id == run_id)
    )
    df = pd.read_sql(stmt, session.bind)
    df["risk_level"] = pd.Categorical(df["risk_level"], categories=["Low", "Medium", "High"])
    return df


def revenue_at_risk(session, run_id):
    """(total, by_city) revenue at risk for a run's High-risk customers:
    monthly_spend = total_spend / months-as-a-customer, projected 6 months
    forward, summed. "Months as a customer" is derived from
    customer.signup_date and this run's analysis_date - both fixed facts
    that can't drift, so it's safe to compute on the fly instead of storing
    it (see db/models.py's RiskScore docstring)."""
    stmt = (
        select(RiskScore.total_spend, Customer.city, Customer.signup_date, AnalysisRun.analysis_date)
        .join(Customer, RiskScore.customer_id == Customer.id)
        .join(AnalysisRun, RiskScore.run_id == AnalysisRun.id)
        .where(RiskScore.run_id == run_id, RiskScore.risk_level == "High")
    )
    df = pd.read_sql(stmt, session.bind)
    if df.empty:
        return 0.0, pd.Series(dtype=float)

    df["signup_date"] = pd.to_datetime(df["signup_date"])
    df["analysis_date"] = pd.to_datetime(df["analysis_date"])
    months_active = ((df["analysis_date"] - df["signup_date"]).dt.days / AVG_DAYS_PER_MONTH).clip(lower=1)
    projected = (df["total_spend"] / months_active) * REVENUE_PROJECTION_MONTHS

    by_city = pd.Series(projected.values, index=df["city"].values).groupby(level=0).sum()
    return float(projected.sum()), by_city


def transactions_for_business(session, business_id):
    """All of a business's transactions, in the column shape src.report.export()
    expects (it only needs customer_id/order_date/amount/status for its own
    revenue-window math)."""
    stmt = select(
        Transaction.id.label("transaction_id"),
        Transaction.customer_id,
        Transaction.order_date,
        Transaction.amount,
        Transaction.category,
        Transaction.status,
    ).where(Transaction.business_id == business_id)
    df = pd.read_sql(stmt, session.bind)
    df["order_date"] = pd.to_datetime(df["order_date"])
    return df


def customer_detail(session, customer_id):
    """Customer info + their transactions + their risk_score across every
    run they've been scored in, oldest first - the Customers page's
    drill-down view."""
    customer = session.get(Customer, customer_id)

    transactions_df = pd.read_sql(
        select(Transaction).where(Transaction.customer_id == customer_id).order_by(Transaction.order_date),
        session.bind,
    )

    score_history_df = pd.read_sql(
        select(
            RiskScore.risk_score,
            RiskScore.risk_level,
            RiskScore.recency_days,
            RiskScore.frequency_90d,
            RiskScore.total_spend,
            RiskScore.spend_trend,
            RiskScore.frequency_trend,
            RiskScore.refund_rate,
            AnalysisRun.run_at,
            AnalysisRun.analysis_date,
        )
        .join(AnalysisRun, RiskScore.run_id == AnalysisRun.id)
        .where(RiskScore.customer_id == customer_id)
        .order_by(AnalysisRun.run_at),
        session.bind,
    )

    return {"customer": customer, "transactions": transactions_df, "score_history": score_history_df}
