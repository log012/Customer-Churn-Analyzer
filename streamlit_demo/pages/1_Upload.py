import os
import sys

_PAGES_DIR = os.path.dirname(os.path.abspath(__file__))
_APP_DIR = os.path.dirname(_PAGES_DIR)
sys.path.insert(0, _APP_DIR)
sys.path.insert(0, os.path.join(os.path.dirname(_APP_DIR), "backend"))

import streamlit as st

from app.services import analysis, ingestion
from app.engine.errors import PipelineInputError
from ui_common import get_default_business_id, get_session

st.set_page_config(page_title="Upload - Customer Churn Analyzer", page_icon="⬆️")
st.title("Upload your data")
st.write(
    "Choose your customer list and your order history. Any messy dates, "
    "currency symbols, or duplicate rows are cleaned up automatically."
)

customers_file = st.file_uploader("Customer list (CSV)", type="csv", key="customers_upload")
transactions_file = st.file_uploader("Order history (CSV)", type="csv", key="transactions_upload")

if st.button("Ingest", type="primary"):
    if customers_file is None or transactions_file is None:
        st.warning("Please choose both files first.")
    else:
        with st.spinner("Reading and cleaning your files..."):
            try:
                with get_session() as session:
                    business_id = get_default_business_id(session)
                    summary = ingestion.ingest_csvs(session, business_id, customers_file, transactions_file)
                st.session_state["last_ingest_summary"] = summary
            except PipelineInputError as exc:
                st.error(str(exc))
                st.session_state.pop("last_ingest_summary", None)
            except Exception:
                st.error(
                    "Something went wrong while reading your files. Please double-check they're "
                    "valid CSV files with the expected columns and try again."
                )
                st.session_state.pop("last_ingest_summary", None)

summary = st.session_state.get("last_ingest_summary")
if summary:
    st.success("Files processed successfully.")

    col1, col2 = st.columns(2)
    col1.metric("Customers loaded", summary["customers_out"], help=f"{summary['customers_in']} rows uploaded")
    col2.metric("Orders loaded", summary["transactions_out"], help=f"{summary['transactions_in']} rows uploaded")

    if summary["duplicate_transaction_rows"]:
        st.info(f"{summary['duplicate_transaction_rows']} exact duplicate order rows were removed automatically.")
    if summary["duplicate_customer_ids"]:
        st.info(
            f"{summary['duplicate_customer_ids']} customers appeared more than once "
            "(e.g. a name typed differently) - merged into one record each."
        )
    if summary["orphan_transactions"]:
        st.warning(
            f"{summary['orphan_transactions']} orders couldn't be matched to a known customer "
            "and were set aside."
        )
    if summary["missing_amount"]:
        st.warning(
            f"{summary['missing_amount']} orders had no listed amount - they're kept on record "
            "(they still count as a visit) but don't count toward revenue totals."
        )
    if summary["negative_completed_amount"]:
        st.warning(
            f"{summary['negative_completed_amount']} orders were marked completed but had a "
            "negative amount - worth double-checking with whoever manages your sales data."
        )

    st.divider()
    if st.button("Run analysis now", type="primary"):
        with st.spinner("Analyzing your customers..."):
            try:
                with get_session() as session:
                    business_id = get_default_business_id(session)
                    analysis.run_analysis(session, business_id, cleaning_log=summary["cleaning_log"])
                st.success("Analysis complete.")
                st.page_link("pages/2_Dashboard.py", label="Open Dashboard", icon="📈")
            except Exception:
                st.error("Something went wrong while analyzing your data. Please try again.")
