import io

import pytest

from db.models import Base
from db.session import get_engine, get_session_factory
from services.businesses import get_or_create_business


@pytest.fixture
def session(tmp_path):
    """A fresh SQLite file per test - possible because every services/*.py
    function takes `session` explicitly instead of importing a global one."""
    engine = get_engine(f"sqlite:///{tmp_path}/test.db")
    Base.metadata.create_all(engine)
    Session = get_session_factory(engine)
    with Session() as session:
        yield session


@pytest.fixture
def business(session):
    return get_or_create_business(session, "Test Business")


def make_csv(rows, columns):
    header = ",".join(columns)
    lines = [",".join(str(v) for v in row) for row in rows]
    return io.BytesIO(("\n".join([header] + lines)).encode("utf-8"))


CUSTOMER_COLUMNS = ["customer_id", "name", "city", "signup_date", "email", "phone", "plan"]
TRANSACTION_COLUMNS = ["transaction_id", "customer_id", "order_date", "amount", "category", "status"]


def make_customers_csv(rows):
    return make_csv(rows, CUSTOMER_COLUMNS)


def make_transactions_csv(rows):
    return make_csv(rows, TRANSACTION_COLUMNS)
