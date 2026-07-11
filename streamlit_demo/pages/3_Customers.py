import os
import sys

_PAGES_DIR = os.path.dirname(os.path.abspath(__file__))
_APP_DIR = os.path.dirname(_PAGES_DIR)
sys.path.insert(0, _APP_DIR)
sys.path.insert(0, os.path.join(os.path.dirname(_APP_DIR), "backend"))

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
import streamlit as st

from app.services import queries
from app.engine.analyzer import RISK_RULES, _score_frequency_drop, _score_recency, _score_spend_trend
from ui_common import format_inr, get_default_business_id, get_session

RISK_COLORS = {"Low": "#4C9A6A", "Medium": "#E0A93B", "High": "#C0392B"}
STATUS_COLORS = {"completed": "#4C9A6A", "cancelled": "#4A7FB5", "refunded": "#C0392B"}

st.set_page_config(page_title="Customers - Customer Churn Analyzer", page_icon="🔍", layout="wide")
st.title("Customers")

with get_session() as session:
    business_id = get_default_business_id(session)
    run = queries.latest_run(session, business_id)

if run is None:
    st.info("No analysis has been run yet.")
    st.page_link("pages/1_Upload.py", label="Go to Upload", icon="⬆️")
    st.stop()

with get_session() as session:
    scores = queries.scores_for_run(session, run.id)

filter_col1, filter_col2, filter_col3 = st.columns(3)
risk_filter = filter_col1.multiselect("Risk level", ["Low", "Medium", "High"], default=["Low", "Medium", "High"])
city_filter = filter_col2.multiselect("City", sorted(scores["city"].unique()), default=sorted(scores["city"].unique()))
plan_filter = filter_col3.multiselect("Plan", sorted(scores["plan"].unique()), default=sorted(scores["plan"].unique()))

filtered = scores[
    scores["risk_level"].isin(risk_filter) & scores["city"].isin(city_filter) & scores["plan"].isin(plan_filter)
].sort_values(["risk_score", "total_spend"], ascending=[False, False])

st.caption(f"{len(filtered)} of {len(scores)} customers shown")

display_cols = {
    "customer_id": "ID", "name": "Name", "city": "City", "plan": "Plan",
    "risk_score": "Risk Score", "risk_level": "Risk Level", "recency_days": "Days Since Last Order",
}
event = st.dataframe(
    filtered.rename(columns=display_cols)[list(display_cols.values())],
    hide_index=True,
    width="stretch",
    on_select="rerun",
    selection_mode="single-row",
)

selected_rows = event.selection.rows if event and event.selection else []
if not selected_rows:
    st.write("Select a customer above to see their details.")
    st.stop()

selected_customer_id = int(filtered.iloc[selected_rows[0]]["customer_id"])

with get_session() as session:
    detail = queries.customer_detail(session, selected_customer_id)

customer = detail["customer"]
score_row = scores[scores["customer_id"] == selected_customer_id].iloc[0]

st.divider()
st.subheader(customer.name)
info_col, gauge_col = st.columns([2, 1])
with info_col:
    st.write(f"**City:** {customer.city}  |  **Plan:** {customer.plan}  |  **Signed up:** {customer.signup_date}")
    st.write(f"**Total spend:** {format_inr(score_row['total_spend'])}  |  **Days since last order:** {score_row['recency_days']}")
with gauge_col:
    color = RISK_COLORS[score_row["risk_level"]]
    st.markdown(
        f"<h2 style='color:{color}; margin-bottom:0;'>{score_row['risk_score']}/10 - {score_row['risk_level']}</h2>",
        unsafe_allow_html=True,
    )
    st.progress(score_row["risk_score"] / 10)

st.markdown(f"**Suggested action:** {score_row['suggested_action']}")

st.subheader("Why they scored this way")
tenure_days = (pd.Timestamp(run.analysis_date) - pd.Timestamp(customer.signup_date)).days
recency_pts = _score_recency(pd.Series([score_row["recency_days"]])).iloc[0]
frequency_pts = _score_frequency_drop(pd.Series([score_row["frequency_trend"]])).iloc[0]
spend_pts = _score_spend_trend(pd.Series([score_row["spend_trend"]])).iloc[0]
tenure_pts = RISK_RULES["short_tenure_points"] if tenure_days < RISK_RULES["short_tenure_days"] else 0
refund_pts = RISK_RULES["high_refund_points"] if score_row["refund_rate"] >= RISK_RULES["high_refund_rate"] else 0

if pd.isna(score_row["recency_days"]):
    recency_text = "Never placed an order"
else:
    recency_text = f"Last ordered {int(score_row['recency_days'])} days ago"
st.write(f"- {recency_text} (+{int(recency_pts)} points)")

if frequency_pts:
    st.write(f"- Ordering {abs(score_row['frequency_trend']) * 100:.0f}% less often than their prior 90-day period (+{int(frequency_pts)} points)")
else:
    st.write("- Order frequency is stable or increasing (+0 points)")

if spend_pts:
    st.write(f"- Spending dropped {abs(score_row['spend_trend']) * 100:.0f}% vs their prior 90-day period (+{int(spend_pts)} points)")
else:
    st.write("- Spending is stable or increasing (+0 points)")

if tenure_pts:
    st.write(f"- New customer - only {tenure_days} days since signup (+{tenure_pts} points)")
else:
    st.write(f"- Established customer, {tenure_days} days since signup (+0 points)")

if refund_pts:
    st.write(f"- Refunded {score_row['refund_rate'] * 100:.0f}% of orders (+{refund_pts} points)")
else:
    st.write(f"- Refund rate is low ({score_row['refund_rate'] * 100:.0f}%, +0 points)")

st.divider()
hist_col, trend_col = st.columns(2)

with hist_col:
    st.subheader("Purchase history")
    transactions = detail["transactions"]
    if transactions.empty:
        st.write("No orders on record.")
    else:
        fig, ax = plt.subplots(figsize=(5, 3.2))
        colors = transactions["status"].map(STATUS_COLORS).fillna("#4A7FB5")
        ax.bar(transactions["order_date"], transactions["amount"].fillna(0), color=colors, width=5)
        ax.set_ylabel("Order amount (₹)")
        ax.spines[["top", "right"]].set_visible(False)
        handles = [plt.Rectangle((0, 0), 1, 1, color=c) for c in STATUS_COLORS.values()]
        ax.legend(handles, STATUS_COLORS.keys(), loc="upper left", fontsize=8)
        fig.autofmt_xdate()
        fig.tight_layout()
        st.pyplot(fig)
        plt.close(fig)

with trend_col:
    st.subheader("Risk score across past runs")
    score_history = detail["score_history"]
    if len(score_history) < 2:
        st.write("Only one analysis run so far - come back after running analysis again to see a trend.")
    else:
        fig, ax = plt.subplots(figsize=(5, 3.2))
        ax.plot(score_history["analysis_date"], score_history["risk_score"], marker="o", color="#4A7FB5")
        ax.set_ylabel("Risk score (0-10)")
        ax.set_ylim(0, 10)
        ax.spines[["top", "right"]].set_visible(False)
        fig.autofmt_xdate()
        fig.tight_layout()
        st.pyplot(fig)
        plt.close(fig)
