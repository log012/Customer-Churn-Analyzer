import os
import sys

_PAGES_DIR = os.path.dirname(os.path.abspath(__file__))
_APP_DIR = os.path.dirname(_PAGES_DIR)
sys.path.insert(0, _APP_DIR)
sys.path.insert(0, os.path.join(os.path.dirname(_APP_DIR), "backend"))

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import streamlit as st

from app.services import queries
from ui_common import format_inr, get_default_business_id, get_session

st.set_page_config(page_title="History - Customer Churn Analyzer", page_icon="📉", layout="wide")
st.title("Is churn getting better or worse?")

with get_session() as session:
    business_id = get_default_business_id(session)
    history = queries.run_history(session, business_id)

    if history.empty:
        st.info("No analysis has been run yet.")
        st.page_link("pages/1_Upload.py", label="Go to Upload", icon="⬆️")
        st.stop()

    # Revenue at risk isn't stored per run (it depends on tenure math re-run
    # at query time - see services/queries.py), so it's computed once per
    # run here rather than during run_analysis itself.
    history["revenue_at_risk"] = [
        queries.revenue_at_risk(session, run_id)[0] for run_id in history["run_id"]
    ]

completed = history[history["status"] == "complete"].sort_values("analysis_date")

st.subheader("Every analysis run")
display = history.rename(
    columns={
        "run_id": "Run", "run_at": "Run At", "analysis_date": "As Of", "status": "Status",
        "Low": "Low", "Medium": "Medium", "High": "High",
    }
).copy()
display["Revenue At Risk"] = history["revenue_at_risk"].apply(format_inr)
st.dataframe(
    display[["Run", "Run At", "As Of", "Status", "Low", "Medium", "High", "Revenue At Risk"]],
    hide_index=True,
    width="stretch",
)

if len(completed) < 2:
    st.info("Run analysis at least twice (at different dates) to see a trend here.")
    st.stop()

st.divider()
col1, col2 = st.columns(2)

# Two separate single-axis charts, not one dual-axis chart - count and
# revenue are different scales/units and would mislead if forced onto
# shared axes with two y-scales.
with col1:
    st.subheader("High-risk customers over time")
    fig, ax = plt.subplots(figsize=(5, 3.2))
    ax.plot(completed["analysis_date"], completed["High"], marker="o", color="#C0392B")
    ax.set_ylabel("High-risk customers")
    ax.spines[["top", "right"]].set_visible(False)
    fig.autofmt_xdate()
    fig.tight_layout()
    st.pyplot(fig)
    plt.close(fig)

with col2:
    st.subheader("Revenue at risk over time")
    fig, ax = plt.subplots(figsize=(5, 3.2))
    ax.plot(completed["analysis_date"], completed["revenue_at_risk"], marker="o", color="#4A7FB5")
    ax.set_ylabel("Revenue at risk (₹)")
    ax.spines[["top", "right"]].set_visible(False)
    fig.autofmt_xdate()
    fig.tight_layout()
    st.pyplot(fig)
    plt.close(fig)
