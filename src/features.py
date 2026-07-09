"""Builds a one-row-per-customer feature table (recency, frequency,
monetary, tenure, spend trend, refund rate) from the cleaned
customers/transactions DataFrames, for use by the risk analyzer.
"""
import numpy as np
import pandas as pd

WINDOW_DAYS = 90


def build_features(customers, transactions, analysis_date=None):
    """Returns one row per customer_id with:
    name, city, plan, tenure_days, total_orders, recency_days,
    frequency_90d, total_spend, avg_order_value, spend_trend,
    frequency_trend, refund_rate.

    Customers with zero transactions still get a row (zeroed metrics,
    recency_days is NaN since they have no last order to measure from -
    the analyzer treats that as maximum recency risk).
    """
    analysis_date = pd.Timestamp.now().normalize() if analysis_date is None else pd.Timestamp(analysis_date)

    # "Completed & priced" transactions are the only ones allowed to
    # contribute to money math: cancelled/refunded orders and rows with a
    # missing amount are excluded here, but still counted as visits below.
    priced_completed = transactions[
        (transactions["status"] == "completed") & transactions["amount"].notna()
    ]

    # --- groupby('customer_id').agg(...): for each customer_id, collapse
    # all their transaction rows into one row of summary stats. Every order
    # counts here (any status) since even a cancelled order is a real visit.
    order_stats = transactions.groupby("customer_id").agg(
        total_orders=("transaction_id", "count"),
        last_order_date=("order_date", "max"),
    )
    order_stats["recency_days"] = (analysis_date - order_stats["last_order_date"]).dt.days

    window_start = analysis_date - pd.Timedelta(days=WINDOW_DAYS)
    prior_window_start = analysis_date - pd.Timedelta(days=2 * WINDOW_DAYS)

    # Boolean mask + groupby: filter to just the last-90-day rows first,
    # *then* group and count - this is the standard pandas "filter, then
    # aggregate" pattern for a rolling window that isn't a fixed calendar period.
    recent_orders = transactions[transactions["order_date"] >= window_start]
    frequency_90d = recent_orders.groupby("customer_id")["transaction_id"].count()

    # Same idea, one window earlier - lets us measure whether ordering
    # *slowed down* (frequency_trend below), not just whether it's low in
    # absolute terms (frequency_90d already covers that on its own).
    prior_orders = transactions[
        (transactions["order_date"] >= prior_window_start) & (transactions["order_date"] < window_start)
    ]
    frequency_90d_prior = prior_orders.groupby("customer_id")["transaction_id"].count()

    recent_spend = (
        priced_completed[priced_completed["order_date"] >= window_start]
        .groupby("customer_id")["amount"]
        .sum()
    )
    prior_spend = (
        priced_completed[
            (priced_completed["order_date"] >= prior_window_start)
            & (priced_completed["order_date"] < window_start)
        ]
        .groupby("customer_id")["amount"]
        .sum()
    )

    monetary = priced_completed.groupby("customer_id").agg(
        total_spend=("amount", "sum"),
        avg_order_value=("amount", "mean"),
    )

    refund_counts = (
        transactions[transactions["status"] == "refunded"]
        .groupby("customer_id")["transaction_id"]
        .count()
    )

    # --- merge: start from customer info, then .join() each stat series
    # onto it by customer_id (a left join, so every customer keeps a row
    # even if they have no matching transactions).
    features = customers.set_index("customer_id")[["name", "city", "plan", "signup_date"]].copy()
    features["tenure_days"] = (analysis_date - features["signup_date"]).dt.days
    features = features.drop(columns="signup_date")

    features = (
        features.join(order_stats[["total_orders", "recency_days"]])
        .join(frequency_90d.rename("frequency_90d"))
        .join(frequency_90d_prior.rename("_frequency_90d_prior"))
        .join(monetary)
        .join(recent_spend.rename("_recent_spend"))
        .join(prior_spend.rename("_prior_spend"))
        .join(refund_counts.rename("refund_count"))
    )

    # Customers with no matching transactions get NaN from the joins above;
    # fillna(0) turns "no data" into "zero activity" for count/sum columns
    # (recency_days is deliberately left as NaN - there is no "zero" for
    # "days since an order that never happened").
    zero_fill_cols = [
        "total_orders", "frequency_90d", "_frequency_90d_prior", "total_spend", "avg_order_value",
        "_recent_spend", "_prior_spend", "refund_count",
    ]
    features[zero_fill_cols] = features[zero_fill_cols].fillna(0).infer_objects(copy=False)
    features[["total_orders", "frequency_90d", "_frequency_90d_prior", "refund_count"]] = features[
        ["total_orders", "frequency_90d", "_frequency_90d_prior", "refund_count"]
    ].astype(int)

    # spend_trend / frequency_trend divide-by-zero rule: no prior-period
    # activity to compare against means a plain percentage is undefined. If
    # there was also no recent activity, nothing changed (0.0). If recent
    # activity appeared from nothing, that's capped at 1.0 (a "100%+
    # increase" signal) instead of producing inf, which would break
    # sorting/scoring downstream.
    def _trend(recent, prior):
        return np.where(prior == 0, np.where(recent == 0, 0.0, 1.0), (recent - prior) / prior)

    features["spend_trend"] = _trend(features["_recent_spend"], features["_prior_spend"])
    # frequency_trend is the same shape as spend_trend but for order counts:
    # negative means the customer is ordering less often than their own
    # immediately-prior 90-day window, independent of whether their
    # lifetime average pace was high or low.
    features["frequency_trend"] = _trend(features["frequency_90d"], features["_frequency_90d_prior"])

    features["refund_rate"] = np.where(
        features["total_orders"] == 0, 0.0, features["refund_count"] / features["total_orders"]
    )

    features = features.drop(columns=["_recent_spend", "_prior_spend", "_frequency_90d_prior", "refund_count"])
    return features.reset_index()


if __name__ == "__main__":
    import pandas as pd

    customers = pd.read_csv("data/processed/cleaned_customers.csv", parse_dates=["signup_date"])
    transactions = pd.read_csv("data/processed/cleaned_transactions.csv", parse_dates=["order_date"])

    feature_table = build_features(customers, transactions)
    pd.set_option("display.width", 160)
    print(feature_table.head(10).to_string())
    print()
    print(feature_table.describe().to_string())
