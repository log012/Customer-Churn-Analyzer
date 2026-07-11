import pandas as pd
import pytest

from app.engine.features import build_features

ANALYSIS_DATE = pd.Timestamp("2024-04-01")
# WINDOW_DAYS=90 -> recent window starts 2024-01-02, prior window starts 2023-10-04


def _customers(rows):
    df = pd.DataFrame(rows, columns=["customer_id", "name", "city", "signup_date", "email", "phone", "plan"])
    df["signup_date"] = pd.to_datetime(df["signup_date"])
    return df


def _transactions(rows):
    df = pd.DataFrame(rows, columns=["transaction_id", "customer_id", "order_date", "amount", "category", "status"])
    df["order_date"] = pd.to_datetime(df["order_date"])
    # build_features expects already-cleaned input (cleaner.py's job is the
    # string-to-float conversion), so numeric-ify amount here directly.
    df["amount"] = pd.to_numeric(df["amount"])
    return df


def _row(features_df, customer_id):
    return features_df.set_index("customer_id").loc[customer_id]


def test_total_orders_and_recency():
    customers = _customers([["C1", "Asha", "Mumbai", "2022-01-01", "a@x.com", "1", "Basic"]])
    transactions = _transactions([
        ["T1", "C1", "2024-01-10", "100", "grocery", "completed"],
        ["T2", "C1", "2024-03-20", "200", "grocery", "completed"],
    ])

    f = build_features(customers, transactions, analysis_date=ANALYSIS_DATE)
    row = _row(f, "C1")

    assert row["total_orders"] == 2
    assert row["recency_days"] == (ANALYSIS_DATE - pd.Timestamp("2024-03-20")).days
    assert row["total_spend"] == pytest.approx(300.0)
    assert row["avg_order_value"] == pytest.approx(150.0)


def test_customer_with_zero_transactions_has_nan_recency():
    customers = _customers([["C1", "Asha", "Mumbai", "2022-01-01", "a@x.com", "1", "Basic"]])
    transactions = _transactions([])  # no transactions at all

    f = build_features(customers, transactions, analysis_date=ANALYSIS_DATE)
    row = _row(f, "C1")

    assert row["total_orders"] == 0
    assert row["total_spend"] == 0
    assert pd.isna(row["recency_days"])


def test_only_completed_priced_orders_count_toward_money():
    customers = _customers([["C1", "Asha", "Mumbai", "2022-01-01", "a@x.com", "1", "Basic"]])
    transactions = _transactions([
        ["T1", "C1", "2024-01-10", "100", "grocery", "completed"],
        ["T2", "C1", "2024-01-11", "500", "grocery", "cancelled"],
        ["T3", "C1", "2024-01-12", "500", "grocery", "refunded"],
        ["T4", "C1", "2024-01-13", None, "grocery", "completed"],  # missing amount
    ])

    f = build_features(customers, transactions, analysis_date=ANALYSIS_DATE)
    row = _row(f, "C1")

    assert row["total_orders"] == 4  # every visit counts, regardless of status/amount
    assert row["total_spend"] == pytest.approx(100.0)  # only the completed+priced one
    assert row["refund_rate"] == pytest.approx(0.25)  # 1 of 4 orders refunded


def test_spend_trend_capped_when_prior_period_spend_is_zero():
    customers = _customers([["C1", "Asha", "Mumbai", "2022-01-01", "a@x.com", "1", "Basic"]])
    transactions = _transactions([
        ["T1", "C1", "2024-02-01", "500", "grocery", "completed"],  # recent window, no prior spend
    ])

    f = build_features(customers, transactions, analysis_date=ANALYSIS_DATE)
    row = _row(f, "C1")

    assert row["spend_trend"] == 1.0


def test_spend_trend_zero_when_no_activity_either_period():
    customers = _customers([["C1", "Asha", "Mumbai", "2022-01-01", "a@x.com", "1", "Basic"]])
    transactions = _transactions([
        ["T1", "C1", "2022-06-01", "500", "grocery", "completed"],  # outside both windows
    ])

    f = build_features(customers, transactions, analysis_date=ANALYSIS_DATE)
    row = _row(f, "C1")

    assert row["spend_trend"] == 0.0


def test_frequency_trend_reflects_a_full_drop():
    customers = _customers([["C1", "Asha", "Mumbai", "2022-01-01", "a@x.com", "1", "Basic"]])
    transactions = _transactions([
        ["T1", "C1", "2023-11-01", "100", "grocery", "completed"],  # prior window: 1 order
        ["T2", "C1", "2023-11-15", "100", "grocery", "completed"],  # prior window: 2nd order
    ])

    f = build_features(customers, transactions, analysis_date=ANALYSIS_DATE)
    row = _row(f, "C1")

    assert row["frequency_90d"] == 0
    assert row["frequency_trend"] == -1.0  # dropped from 2 prior orders to 0 recent orders


def test_tenure_days_from_signup_date():
    customers = _customers([["C1", "Asha", "Mumbai", "2024-01-01", "a@x.com", "1", "Basic"]])
    transactions = _transactions([["T1", "C1", "2024-02-01", "100", "grocery", "completed"]])

    f = build_features(customers, transactions, analysis_date=ANALYSIS_DATE)
    row = _row(f, "C1")

    assert row["tenure_days"] == (ANALYSIS_DATE - pd.Timestamp("2024-01-01")).days
