import io

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.exc import OperationalError

from app.core.dependencies import get_db
from app.db.models import Base, Business
from app.db.session import get_engine, get_session_factory
from app.main import app
from app.services.businesses import get_or_create_business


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


@pytest.fixture
def client(tmp_path):
    """A FastAPI TestClient wired to its own temp-SQLite database (get_db
    overridden), shared by every test that drives the app over real HTTP -
    auth flows and the tenant isolation test alike. The session factory is
    exposed as client.db_session_factory so a test can open its own direct
    session to seed data (e.g. via services.ingestion/analysis) against the
    exact same database the TestClient's requests will see."""
    engine = get_engine(f"sqlite:///{tmp_path}/test_client.db")
    Base.metadata.create_all(engine)
    Session = get_session_factory(engine)

    def _override_get_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    # app.state.limiter's in-memory counters persist for the whole process
    # (the app is a single module-level object shared by every test) - reset
    # them so one test's login/register calls never 429 an unrelated test.
    app.state.limiter.reset()
    try:
        test_client = TestClient(app)
        test_client.db_session_factory = Session
        yield test_client
    finally:
        app.dependency_overrides.pop(get_db, None)


@pytest.fixture
def postgres_session():
    """Connects to the real docker-compose Postgres (DATABASE_URL's
    default) rather than a temp SQLite file - skipped if it's unreachable,
    so the rest of the suite still runs without Docker up. This is the one
    fixture that exercises real dialect-specific SQL (see
    app/services/ingestion.py's _insert dialect switch), which the fast
    SQLite-backed `session` fixture above can't catch."""
    try:
        engine = get_engine()
        with engine.connect():
            pass
    except OperationalError:
        pytest.skip("PostgreSQL isn't reachable (is `docker compose up -d` running?)")

    Base.metadata.create_all(engine)
    Session = get_session_factory(engine)
    with Session() as session:
        yield session
        # Cascade delete cleans up everything this test created under its
        # own business(es), leaving the shared dev database as it found it.
        session.execute(delete(Business).where(Business.name.like("Test Business (postgres)%")))
        session.commit()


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
