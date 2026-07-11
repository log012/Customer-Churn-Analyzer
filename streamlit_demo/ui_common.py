"""Shared helpers for every Streamlit page: a cached DB engine, the
single-business helper, and Indian-style currency formatting.
"""
import os

import streamlit as st

from app.db.models import Base
from app.db.session import get_engine as _get_engine
from app.db.session import get_session_factory
from app.services.businesses import get_or_create_business


_DEMO_DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
# This frozen demo is intentionally decoupled from the real backend's
# Postgres database (backend/app/db/session.py now defaults there) - it
# keeps its own small, self-contained SQLite file so it stays a true
# zero-setup "clone and run" marketing demo, independent of docker-compose.
_DEMO_DATABASE_URL = "sqlite:///" + os.path.join(_DEMO_DATA_DIR, "churn.db").replace("\\", "/")


@st.cache_resource
def _cached_engine():
    """Also creates any missing tables on first use - hosted platforms like
    Streamlit Community Cloud only ever run `streamlit run streamlit_demo/Home.py`,
    with no separate setup step to run migrations first."""
    os.makedirs(_DEMO_DATA_DIR, exist_ok=True)
    engine = _get_engine(_DEMO_DATABASE_URL)
    Base.metadata.create_all(engine)
    return engine


def get_session():
    """A fresh Session per call - cheap, and avoids sharing one Session
    object across Streamlit reruns where its internal state could go stale."""
    return get_session_factory(_cached_engine())()


def get_default_business_id(session):
    return get_or_create_business(session).id  # "My Business" - services.businesses' own default


def format_inr(amount):
    """Indian digit grouping (₹12,34,567) - last 3 digits, then groups of 2 -
    which Python's built-in `,` format spec doesn't produce."""
    if amount is None:
        return "₹0"
    amount = round(amount)
    negative = amount < 0
    digits = str(abs(amount))

    if len(digits) <= 3:
        grouped = digits
    else:
        last_three, rest = digits[-3:], digits[:-3]
        groups = []
        while len(rest) > 2:
            groups.insert(0, rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.insert(0, rest)
        grouped = ",".join(groups) + "," + last_three

    return f"{'-' if negative else ''}₹{grouped}"
