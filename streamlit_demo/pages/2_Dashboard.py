import os
import sys
import tempfile

_PAGES_DIR = os.path.dirname(os.path.abspath(__file__))
_APP_DIR = os.path.dirname(_PAGES_DIR)
sys.path.insert(0, _APP_DIR)
sys.path.insert(0, os.path.join(os.path.dirname(_APP_DIR), "backend"))

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import streamlit as st

from app.services import queries
from app.engine.report import export as export_excel
from ui_common import format_inr, get_default_business_id, get_session

# Status palette validated with the dataviz skill's checker (CVD-safe,
# Low=good/Medium=warning/High=critical) - same colors as the CLI's Excel charts.
RISK_COLORS = {"Low": "#4C9A6A", "Medium": "#E0A93B", "High": "#C0392B"}
RISK_ORDER = ["Low", "Medium", "High"]

st.set_page_config(page_title="Dashboard - Customer Churn Analyzer", page_icon="📈", layout="wide")
st.title("Dashboard")

with get_session() as session:
    business_id = get_default_business_id(session)
    run = queries.latest_run(session, business_id)

if run is None:
    st.info("No analysis has been run yet.")
    st.page_link("pages/1_Upload.py", label="Go to Upload", icon="⬆️")
    st.stop()

with get_session() as session:
    scores = queries.scores_for_run(session, run.id, business_id)
    total_at_risk, by_city = queries.revenue_at_risk(session, run.id, business_id)

st.caption(f"Analysis as of {run.analysis_date} - run at {run.run_at:%Y-%m-%d %H:%M}")

counts = scores["risk_level"].value_counts()
col1, col2, col3, col4, col5 = st.columns(5)
col1.metric("Total customers", len(scores))
col2.metric("Low risk", int(counts.get("Low", 0)))
col3.metric("Medium risk", int(counts.get("Medium", 0)))
col4.metric("High risk", int(counts.get("High", 0)))
col5.metric("Revenue at risk", format_inr(total_at_risk), help="High-risk customers' spend, projected 6 months forward")

st.divider()

chart_col1, chart_col2, chart_col3 = st.columns(3)

with chart_col1:
    st.subheader("Customers by risk level")
    level_counts = counts.reindex(RISK_ORDER).fillna(0)
    fig, ax = plt.subplots(figsize=(4, 3.2))
    bars = ax.bar(level_counts.index, level_counts.values, color=[RISK_COLORS[l] for l in RISK_ORDER])
    ax.bar_label(bars, padding=3)  # direct labels: the amber bar fails contrast-vs-surface alone
    ax.set_ylabel("Customers")
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    st.pyplot(fig)
    plt.close(fig)

with chart_col2:
    st.subheader("Revenue at risk by city")
    if by_city.empty:
        st.write("No High-risk customers.")
    else:
        by_city = by_city.sort_values(ascending=False)
        fig, ax = plt.subplots(figsize=(4, 3.2))
        ax.bar(by_city.index, by_city.values, color=RISK_COLORS["High"])
        ax.set_ylabel("Revenue at risk (₹)")
        ax.spines[["top", "right"]].set_visible(False)
        plt.xticks(rotation=45, ha="right")
        fig.tight_layout()
        st.pyplot(fig)
        plt.close(fig)

with chart_col3:
    st.subheader("Risk score distribution")
    fig, ax = plt.subplots(figsize=(4, 3.2))
    score_counts = scores["risk_score"].value_counts().reindex(range(11), fill_value=0)
    ax.bar(score_counts.index, score_counts.values, color="#4A7FB5")
    ax.set_xlabel("Risk score (0-10)")
    ax.set_ylabel("Customers")
    ax.set_xticks(range(11))
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    st.pyplot(fig)
    plt.close(fig)

st.divider()
st.subheader("Top 20 customers to act on")
st.caption("Sorted by risk score, then by how much they've spent - the ones with the most money at stake.")

top20 = scores.sort_values(["risk_score", "total_spend"], ascending=[False, False]).head(20).copy()
top20["Total Spend"] = top20["total_spend"].apply(format_inr)
display_cols = {
    "name": "Name", "city": "City", "risk_score": "Risk Score", "risk_level": "Risk Level",
    "recency_days": "Days Since Last Order", "Total Spend": "Total Spend", "suggested_action": "Suggested Action",
}
st.dataframe(
    top20.rename(columns=display_cols)[list(display_cols.values())],
    hide_index=True,
    width="stretch",
)

st.divider()
with tempfile.TemporaryDirectory() as tmp_dir:
    with get_session() as session:
        transactions_df = queries.transactions_for_business(session, business_id)
    xlsx_path = export_excel(scores, transactions_df, tmp_dir, analysis_date=run.analysis_date)
    with open(xlsx_path, "rb") as f:
        st.download_button(
            "Download full Excel report",
            data=f.read(),
            file_name="at_risk_customers.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
