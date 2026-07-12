import os
import sys

# Make both this directory (for ui_common) and backend/ (for the app.db /
# app.services / app.engine packages) importable, regardless of Streamlit's
# own sys.path handling. This frozen demo lives alongside backend/, not
# inside it, so backend/ is a sibling directory, not a parent.
_APP_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.dirname(_APP_DIR)
sys.path.insert(0, _APP_DIR)
sys.path.insert(0, os.path.join(_REPO_ROOT, "backend"))

import streamlit as st

from app.services import queries
from ui_common import format_inr, get_default_business_id, get_session

st.set_page_config(page_title="Customer Churn Analyzer", page_icon="📊")

st.title("Customer Churn Analyzer")
st.write(
    "This tool looks at your customer list and order history, and tells you "
    "which customers are at risk of leaving - so you can reach out before "
    "they go."
)

with get_session() as session:
    business_id = get_default_business_id(session)
    run = queries.latest_run(session, business_id)

if run is None:
    st.info("You haven't uploaded any data yet.")
    st.page_link("pages/1_Upload.py", label="Go to Upload", icon="⬆️")
else:
    with get_session() as session:
        scores = queries.scores_for_run(session, run.id, business_id)
        total_at_risk, _ = queries.revenue_at_risk(session, run.id, business_id)

    counts = scores["risk_level"].value_counts()
    st.success(f"Latest analysis: {run.analysis_date} ({len(scores)} customers)")

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Total customers", len(scores))
    col2.metric("High risk", int(counts.get("High", 0)))
    col3.metric("Medium risk", int(counts.get("Medium", 0)))
    col4.metric("Revenue at risk", format_inr(total_at_risk))

    st.page_link("pages/2_Dashboard.py", label="Open Dashboard", icon="📈")

st.divider()
st.caption(
    "Needs two files: a customer list and an order history (CSV). "
    "See the Upload page to get started."
)
