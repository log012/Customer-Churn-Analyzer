"""Business lookup/creation - shared by the Streamlit app and one-off
scripts, so there's a single place that knows how "the current business"
is resolved (a real business switcher is Stage B work)."""
from sqlalchemy import select

from app.db.models import Business


def get_or_create_business(session, name="My Business"):
    business = session.execute(select(Business).where(Business.name == name)).scalar_one_or_none()
    if business is None:
        business = Business(name=name)
        session.add(business)
        session.commit()
    return business
