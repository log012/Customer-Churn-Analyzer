"""Scores each customer's churn risk (0-10) from their feature row using a
transparent, adjustable rule-based formula, and assigns a Low/Medium/High
risk_level.
"""
import numpy as np
import pandas as pd

# Every threshold and point value used for scoring lives here so a
# non-programmer can read and tune the rules without touching the scoring
# logic below. Each factor's points are checked as "value <= threshold" in
# ascending order; anything above the last threshold gets max_points.
RISK_RULES = {
    "recency_days": {
        # (threshold_days, points_if_at_or_below), checked smallest-first
        "thresholds": [(30, 0), (90, 1), (180, 2), (365, 3)],
        "default_points": 4,       # more than 365 days since last order
        "never_ordered_points": 4,  # customers with no orders at all (NaN recency)
    },
    "frequency_drop": {
        # thresholds are upper bounds on frequency_trend (recent vs prior
        # 90-day order count), checked most-severe-first - more negative
        # means orders fell off harder.
        "thresholds": [(-0.5, 2), (-0.1, 1)],
        "default_points": 0,  # stable or increasing order frequency
    },
    "spend_trend": {
        # more negative trend = bigger risk; thresholds are upper bounds on
        # trend, checked most-severe-first.
        "thresholds": [(-0.5, 2), (-0.1, 1)],
        "default_points": 0,  # stable or increasing spend
    },
    "short_tenure_days": 90,   # below this, +1 point
    "short_tenure_points": 1,
    "high_refund_rate": 0.3,   # at or above this, +1 point
    "high_refund_points": 1,
}

# risk_score cutoffs for pd.cut: (score <= bound) -> label
RISK_LEVEL_BINS = [-0.1, 3, 6, 10]
RISK_LEVEL_LABELS = ["Low", "Medium", "High"]


def _score_thresholds(values, thresholds, default_points, na_points=None):
    """Assigns points using the first threshold (bound, points) - in the
    order given - where value <= bound; default_points if no bound matches.
    `thresholds` must be sorted so the first match is the one that should
    win (e.g. strictest bound first) - a shrinking `remaining` mask stops
    later, looser bounds from overwriting an earlier, more specific match."""
    points = pd.Series(default_points, index=values.index, dtype=float)
    if na_points is not None:
        points[values.isna()] = na_points
    remaining = values.notna()
    for bound, score in thresholds:
        mask = remaining & (values <= bound)
        points[mask] = score
        remaining &= ~mask
    return points


def _score_recency(recency_days):
    rules = RISK_RULES["recency_days"]
    return _score_thresholds(
        recency_days, rules["thresholds"], rules["default_points"], na_points=rules["never_ordered_points"]
    )


def _score_frequency_drop(frequency_trend):
    # frequency_trend compares a customer's last-90-day order count to their
    # immediately-prior 90-day count, so this only fires on an actual
    # behavioral slowdown - not simply "hasn't ordered recently," which
    # recency_days already covers.
    rules = RISK_RULES["frequency_drop"]
    return _score_thresholds(frequency_trend, rules["thresholds"], rules["default_points"])


def _score_spend_trend(spend_trend):
    rules = RISK_RULES["spend_trend"]
    return _score_thresholds(spend_trend, rules["thresholds"], rules["default_points"])


def score_risk(features):
    """Adds risk_score (0-10) and risk_level (Low/Medium/High) columns."""
    features = features.copy()

    recency_points = _score_recency(features["recency_days"])
    frequency_points = _score_frequency_drop(features["frequency_trend"])
    spend_points = _score_spend_trend(features["spend_trend"])
    tenure_points = np.where(
        features["tenure_days"] < RISK_RULES["short_tenure_days"], RISK_RULES["short_tenure_points"], 0
    )
    refund_points = np.where(
        features["refund_rate"] >= RISK_RULES["high_refund_rate"], RISK_RULES["high_refund_points"], 0
    )

    features["risk_score"] = (
        recency_points + frequency_points + spend_points + tenure_points + refund_points
    ).clip(upper=10).round().astype(int)

    # pd.cut buckets a continuous score into labeled ranges using the
    # thresholds above - e.g. score 5 falls in (3, 6] -> "Medium".
    features["risk_level"] = pd.cut(
        features["risk_score"], bins=RISK_LEVEL_BINS, labels=RISK_LEVEL_LABELS
    )
    return features


if __name__ == "__main__":
    import pandas as pd

    from app.engine.features import build_features

    customers = pd.read_csv("data/processed/cleaned_customers.csv", parse_dates=["signup_date"])
    transactions = pd.read_csv("data/processed/cleaned_transactions.csv", parse_dates=["order_date"])

    feature_table = build_features(customers, transactions)
    scored = score_risk(feature_table)

    print("Risk level distribution:")
    print(scored["risk_level"].value_counts().sort_index().to_string())
    print()
    print("Risk score distribution:")
    print(scored["risk_score"].value_counts().sort_index().to_string())
