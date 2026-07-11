"""Exports the scored customer table to output/at_risk_customers.xlsx
(Summary + High Risk sheets, formatted for a non-technical reader) and
saves supporting charts to output/charts/.
"""
import os

import matplotlib
matplotlib.use("Agg")  # write PNGs without needing a display/GUI backend
import matplotlib.pyplot as plt
import pandas as pd
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

REVENUE_WINDOW_DAYS = 180  # "last 6 months" for the revenue-at-risk figure

RUPEE_FORMAT = '"₹"#,##0'


def _suggest_action(row):
    """One clear rule per row, checked in priority order - a non-programmer
    can read this top-to-bottom and see exactly why each action was picked."""
    if pd.isna(row["recency_days"]) or row["recency_days"] > 120:
        return "Win-back offer"
    if row["refund_rate"] >= 0.3:
        return "Investigate refund complaints"
    if row["spend_trend"] <= -0.3:
        return "Retention call / loyalty discount"
    return "Personal check-in"


def _recent_completed_spend(transactions, analysis_date, days=REVENUE_WINDOW_DAYS):
    """Sum of completed, priced transactions in the last `days` days, per
    customer_id - used for the 'revenue at risk' figures below."""
    window_start = analysis_date - pd.Timedelta(days=days)
    recent = transactions[
        (transactions["status"] == "completed")
        & transactions["amount"].notna()
        & (transactions["order_date"] >= window_start)
    ]
    return recent.groupby("customer_id")["amount"].sum()


def _autosize_and_bold(worksheet, dataframe):
    """Bold the header row and size each column to fit its longest value -
    openpyxl doesn't do this automatically."""
    for col_idx, column in enumerate(dataframe.columns, start=1):
        cell = worksheet.cell(row=1, column=col_idx)
        cell.font = Font(bold=True)
        longest = max([len(str(column))] + [len(str(v)) for v in dataframe[column]])
        worksheet.column_dimensions[get_column_letter(col_idx)].width = min(longest + 2, 40)


def _apply_rupee_format(worksheet, dataframe, columns):
    """Apply the ₹ number format to specific columns (openpyxl is 1-indexed
    and row 1 is the header, so data starts at row 2)."""
    for col_name in columns:
        col_idx = dataframe.columns.get_loc(col_name) + 1
        for row_idx in range(2, len(dataframe) + 2):
            worksheet.cell(row=row_idx, column=col_idx).number_format = RUPEE_FORMAT


def _write_summary_sheet(writer, scored, revenue_at_risk):
    total = len(scored)
    counts = scored["risk_level"].value_counts().reindex(["Low", "Medium", "High"]).fillna(0).astype(int)

    summary = pd.DataFrame(
        {
            "Risk Level": ["Low", "Medium", "High"],
            "Customers": counts.values,
            "% of Customers": (counts.values / total * 100).round(1),
        }
    )
    summary.to_excel(writer, sheet_name="Summary", index=False, startrow=1)

    worksheet = writer.sheets["Summary"]
    worksheet["A1"] = f"Total customers: {total}"
    worksheet["A1"].font = Font(bold=True)
    _autosize_and_bold(worksheet, summary)
    # header row was written at startrow=1, i.e. Excel row 2 - rebold it there
    for col_idx in range(1, len(summary.columns) + 1):
        worksheet.cell(row=2, column=col_idx).font = Font(bold=True)

    revenue_row = len(summary) + 4
    worksheet.cell(row=revenue_row, column=1, value="Total revenue at risk (High risk, last 6 months)").font = Font(bold=True)
    revenue_cell = worksheet.cell(row=revenue_row, column=2, value=revenue_at_risk)
    revenue_cell.number_format = RUPEE_FORMAT


def _write_high_risk_sheet(writer, high_risk):
    columns = ["name", "city", "plan", "recency_days", "total_spend", "risk_score", "suggested_action"]
    display_names = {
        "name": "Name", "city": "City", "plan": "Plan", "recency_days": "Days Since Last Order",
        "total_spend": "Total Spend", "risk_score": "Risk Score", "suggested_action": "Suggested Action",
    }
    sheet = high_risk[columns].sort_values("total_spend", ascending=False).rename(columns=display_names)
    sheet.to_excel(writer, sheet_name="High Risk", index=False)

    worksheet = writer.sheets["High Risk"]
    _autosize_and_bold(worksheet, sheet)
    _apply_rupee_format(worksheet, sheet, ["Total Spend"])


def _save_charts(scored, revenue_by_city, charts_dir):
    os.makedirs(charts_dir, exist_ok=True)

    counts = scored["risk_level"].value_counts().reindex(["Low", "Medium", "High"]).fillna(0)
    fig, ax = plt.subplots(figsize=(6, 4))
    ax.bar(counts.index.astype(str), counts.values, color=["#4C9A6A", "#E0A93B", "#C0392B"])
    ax.set_title("Customers by Risk Level")
    ax.set_ylabel("Customers")
    fig.tight_layout()
    fig.savefig(os.path.join(charts_dir, "risk_level_distribution.png"))
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(6, 4))
    revenue_by_city.sort_values(ascending=False).plot(kind="bar", ax=ax, color="#C0392B")
    ax.set_title("Revenue at Risk by City (High Risk, last 6 months)")
    ax.set_ylabel("Revenue at risk (₹)")
    fig.tight_layout()
    fig.savefig(os.path.join(charts_dir, "revenue_at_risk_by_city.png"))
    plt.close(fig)


def export(scored, transactions, output_dir, analysis_date=None):
    """Writes output/at_risk_customers.xlsx and output/charts/*.png."""
    analysis_date = pd.Timestamp.now().normalize() if analysis_date is None else pd.Timestamp(analysis_date)

    scored = scored.copy()
    scored["suggested_action"] = scored.apply(_suggest_action, axis=1)

    recent_spend = _recent_completed_spend(transactions, analysis_date)
    high_risk = scored[scored["risk_level"] == "High"].copy()
    high_risk_recent_spend = recent_spend.reindex(high_risk["customer_id"]).fillna(0)
    revenue_at_risk = high_risk_recent_spend.sum()

    revenue_by_city = (
        pd.Series(high_risk_recent_spend.values, index=high_risk["city"].values)
        .groupby(level=0)
        .sum()
    )

    os.makedirs(output_dir, exist_ok=True)
    xlsx_path = os.path.join(output_dir, "at_risk_customers.xlsx")
    with pd.ExcelWriter(xlsx_path, engine="openpyxl") as writer:
        _write_summary_sheet(writer, scored, revenue_at_risk)
        _write_high_risk_sheet(writer, high_risk)

    _save_charts(scored, revenue_by_city, os.path.join(output_dir, "charts"))
    return xlsx_path


if __name__ == "__main__":
    from app.engine.analyzer import score_risk
    from app.engine.features import build_features

    customers = pd.read_csv("data/processed/cleaned_customers.csv", parse_dates=["signup_date"])
    transactions = pd.read_csv("data/processed/cleaned_transactions.csv", parse_dates=["order_date"])

    feature_table = build_features(customers, transactions)
    scored = score_risk(feature_table)
    path = export(scored, transactions, "output")
    print(f"Wrote {path}")
