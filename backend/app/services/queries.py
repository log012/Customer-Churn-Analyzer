"""Read-only queries the UI needs. Every function takes `session` explicitly
(see services/analysis.py's docstring on why) and returns either an ORM
object or a plain DataFrame - never raw SQL rows.

Every function that looks up a specific resource (a run, a customer) also
takes business_id and scopes the query by it - a foreign id then simply
doesn't match anything, the same as if it didn't exist, rather than relying
on a separate "does this belong to me" check that a future caller could
forget (CLAUDE.md's non-negotiable rule 3).
"""
import pandas as pd
from sqlalchemy import func, select

from app.db.models import AnalysisRun, Customer, RiskScore, Transaction
from app.engine.analyzer import RISK_RULES, _score_frequency_drop, _score_recency, _score_spend_trend

REVENUE_PROJECTION_MONTHS = 6
AVG_DAYS_PER_MONTH = 30.44
DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 200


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


def run_history_with_revenue(session, business_id):
    """run_history plus a revenue_at_risk column per run - what both the
    API's /api/history and streamlit_demo's History page need; kept in one
    place so there's exactly one copy of this loop."""
    history = run_history(session, business_id)
    history["revenue_at_risk"] = [
        revenue_at_risk(session, run_id, business_id)[0] for run_id in history["run_id"]
    ]
    return history


def scores_for_run(session, run_id, business_id):
    """Customer info + their score for one run, in the exact column names
    app.engine.report.export() already expects - so this DataFrame can be
    handed straight to it for the Excel download, unmodified."""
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
        .join(AnalysisRun, RiskScore.run_id == AnalysisRun.id)
        .where(RiskScore.run_id == run_id, AnalysisRun.business_id == business_id)
    )
    df = pd.read_sql(stmt, session.bind)
    df["risk_level"] = pd.Categorical(df["risk_level"], categories=["Low", "Medium", "High"])
    return df


def scores_for_run_paginated(
    session, run_id, business_id, risk_level=None, city=None, search=None, limit=DEFAULT_PAGE_SIZE, offset=0
):
    """Same scoped join as scores_for_run, plus optional risk_level/city/
    search filters and LIMIT/OFFSET applied in SQL (not in pandas
    afterward) so paging a large customer list doesn't mean fetching it
    all first. Returns (rows_df, total_count) - total_count is the
    filtered count, for the client's pager to know how many pages there
    are."""
    limit = max(1, min(limit, MAX_PAGE_SIZE))

    base = (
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
        .join(AnalysisRun, RiskScore.run_id == AnalysisRun.id)
        .where(RiskScore.run_id == run_id, AnalysisRun.business_id == business_id)
    )
    if risk_level is not None:
        base = base.where(RiskScore.risk_level == risk_level)
    if city is not None:
        base = base.where(Customer.city == city)
    if search is not None:
        # .ilike() compiles portably for both Postgres (native ILIKE) and
        # SQLite (SQLAlchemy emulates it as lower(x) LIKE lower(y)) - same
        # dialect-portability approach already used in services/ingestion.py.
        base = base.where(Customer.name.ilike(f"%{search}%"))

    # Count the filtered set without re-specifying the where clauses: wrap
    # the filtered selectable as a subquery and count its rows.
    total_count = session.execute(select(func.count()).select_from(base.subquery())).scalar() or 0

    # Tiebreak by total_spend (not Customer.id) so "top of the list" means
    # "most money at stake" - the same ordering the Stage A dashboard used
    # for its highest-risk table.
    page_stmt = (
        base.order_by(RiskScore.risk_score.desc(), RiskScore.total_spend.desc()).limit(limit).offset(max(0, offset))
    )
    df = pd.read_sql(page_stmt, session.bind)
    df["risk_level"] = pd.Categorical(df["risk_level"], categories=["Low", "Medium", "High"])
    return df, int(total_count)


def revenue_at_risk(session, run_id, business_id):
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
        .where(RiskScore.run_id == run_id, RiskScore.risk_level == "High", AnalysisRun.business_id == business_id)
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
    """All of a business's transactions, in the column shape
    app.engine.report.export() expects (it only needs
    customer_id/order_date/amount/status for its own revenue-window math)."""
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


def customer_detail(session, customer_id, business_id):
    """Customer info + their transactions + their risk_score across every
    run they've been scored in, oldest first - the Customers page's
    drill-down view. Returns None if customer_id doesn't belong to
    business_id, so a foreign id is indistinguishable from a missing one."""
    customer = session.execute(
        select(Customer).where(Customer.id == customer_id, Customer.business_id == business_id)
    ).scalar_one_or_none()
    if customer is None:
        return None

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
            RiskScore.suggested_action,
            AnalysisRun.run_at,
            AnalysisRun.analysis_date,
        )
        .join(AnalysisRun, RiskScore.run_id == AnalysisRun.id)
        .where(RiskScore.customer_id == customer_id)
        .order_by(AnalysisRun.run_at),
        session.bind,
    )

    return {"customer": customer, "transactions": transactions_df, "score_history": score_history_df}


def explain_score(recency_days, frequency_trend, spend_trend, tenure_days, refund_rate):
    """Plain-English reasons behind a risk score, one per RISK_RULES factor.
    Built directly from analyzer.RISK_RULES and its scoring helpers (not a
    second copy of the thresholds), so this can never drift from what
    actually produced the score - the same approach
    streamlit_demo/pages/3_Customers.py already used inline; this is that
    logic, in one place both it and the API call."""
    reasons = []

    recency_points = _score_recency(pd.Series([recency_days])).iloc[0]
    if pd.isna(recency_days):
        reasons.append(f"Never placed an order (+{int(recency_points)} points)")
    else:
        reasons.append(f"Last ordered {int(recency_days)} days ago (+{int(recency_points)} points)")

    frequency_points = _score_frequency_drop(pd.Series([frequency_trend])).iloc[0]
    if frequency_points:
        reasons.append(
            f"Ordering {abs(frequency_trend) * 100:.0f}% less often than their prior 90-day period "
            f"(+{int(frequency_points)} points)"
        )
    else:
        reasons.append("Order frequency is stable or increasing (+0 points)")

    spend_points = _score_spend_trend(pd.Series([spend_trend])).iloc[0]
    if spend_points:
        reasons.append(
            f"Spending dropped {abs(spend_trend) * 100:.0f}% vs their prior 90-day period (+{int(spend_points)} points)"
        )
    else:
        reasons.append("Spending is stable or increasing (+0 points)")

    if tenure_days < RISK_RULES["short_tenure_days"]:
        reasons.append(f"New customer - only {tenure_days} days since signup (+{RISK_RULES['short_tenure_points']} points)")
    else:
        reasons.append(f"Established customer, {tenure_days} days since signup (+0 points)")

    if refund_rate >= RISK_RULES["high_refund_rate"]:
        reasons.append(f"Refunded {refund_rate * 100:.0f}% of orders (+{RISK_RULES['high_refund_points']} points)")
    else:
        reasons.append(f"Refund rate is low ({refund_rate * 100:.0f}%, +0 points)")

    return reasons
