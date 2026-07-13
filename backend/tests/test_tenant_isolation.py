"""THE tenant isolation test. Business A must never be able to reach
business B's data through any /api endpoint - neither by pointing the
X-Business-Id header at B while authenticated as A, nor by naming one of
B's resources directly in a path parameter while A's own business resolves
normally.

Routes are discovered from the running app (not a hand-written list), so a
future endpoint that forgets tenant scoping fails this test automatically
instead of silently passing by omission. An unrecognized path-param name
is a hard failure with an explicit message, not a skip - the whole point
is that a forgotten route can't opt out of being tested.
"""
import re

import pytest
from sqlalchemy import func, select

from app.db.models import AnalysisRun, BusinessUser, Customer, Role
from app.main import app
from app.services.analysis import run_analysis
from app.services.ingestion import ingest_csvs
from tests.conftest import make_customers_csv, make_transactions_csv

BIZ_A = {
    "email": "owner-a@example.com",
    "password": "correct-horse-battery-staple",
    "full_name": "Owner A",
    "business_name": "Business A",
}
BIZ_B = {
    "email": "owner-b@example.com",
    "password": "correct-horse-battery-staple",
    "full_name": "Owner B",
    "business_name": "Business B",
}

CUSTOMERS_A = [["CA1", "Alpha Customer", "Alpha City", "2024-01-01", "a@x.com", "111", "Basic"]]
TRANSACTIONS_A = [["TA1", "CA1", "2024-02-01", "500", "grocery", "completed"]]

# A recognizably different name/city than A's, so the leak check has
# something distinctive to look for in a response body.
CUSTOMERS_B = [["CB1", "Bravo Customer", "Bravo City", "2024-01-01", "b@x.com", "222", "Premium"]]
TRANSACTIONS_B = [["TB1", "CB1", "2024-02-01", "700", "grocery", "completed"]]

ANALYSIS_DATE = "2024-06-01"

# A schema-valid body for routes whose request body has required fields -
# an empty {} would 422 on Pydantic validation before ever reaching the
# tenancy check, which would wrongly look like "isolation held."
BODY_OVERRIDES = {
    "/api/uploads/{upload_id}/mapping": {"mapping": {}},
    "/api/team/invite": {"email": "isolation-attempt@example.com", "full_name": "Attacker", "role": "viewer"},
    "/api/team/members/{business_user_id}": {"role": "viewer"},
}


@pytest.fixture
def two_tenants(client):
    """Registers two independent businesses via the real /auth/register
    flow, ingests different tiny data into each via the real ingestion/
    analysis pipeline (not hand-inserted rows), and leaves `client`
    authenticated as A. Returns (a_business_id, b_business_id,
    b_customer_id, b_run_id, b_upload_id, b_owner_membership_id)."""
    client.post("/auth/register", json=BIZ_A)
    a_business_id = client.get("/auth/me").json()["businesses"][0]["business_id"]

    with client.db_session_factory() as session:
        ingest_csvs(session, a_business_id, make_customers_csv(CUSTOMERS_A), make_transactions_csv(TRANSACTIONS_A))
        run_analysis(session, a_business_id, analysis_date=ANALYSIS_DATE)

    client.cookies.clear()
    client.post("/auth/register", json=BIZ_B)
    b_business_id = client.get("/auth/me").json()["businesses"][0]["business_id"]

    with client.db_session_factory() as session:
        ingest_csvs(session, b_business_id, make_customers_csv(CUSTOMERS_B), make_transactions_csv(TRANSACTIONS_B))
        b_run = run_analysis(session, b_business_id, analysis_date=ANALYSIS_DATE)
        b_customer_id = session.execute(
            select(Customer.id).where(Customer.business_id == b_business_id)
        ).scalar_one()
        b_owner_membership_id = session.execute(
            select(BusinessUser.id).where(BusinessUser.business_id == b_business_id, BusinessUser.role == Role.owner)
        ).scalar_one()

    # An Upload belonging to B too, so the column-mapper endpoints get
    # attacked with a real foreign resource just like runs/customers do.
    upload_response = client.post(
        "/api/uploads",
        files={"file": ("transactions.csv", make_transactions_csv(TRANSACTIONS_B).read(), "text/csv")},
        data={"file_kind": "transactions"},
    )
    assert upload_response.status_code == 201, upload_response.text
    b_upload_id = upload_response.json()["upload_id"]

    # Back to A, so every attack below rides A's real session cookies.
    client.cookies.clear()
    client.post("/auth/login", json={"email": BIZ_A["email"], "password": BIZ_A["password"]})

    return a_business_id, b_business_id, b_customer_id, b_run.id, b_upload_id, b_owner_membership_id


def _flatten_routes(routes):
    """FastAPI's `app.routes` doesn't necessarily list every endpoint as a
    flat APIRoute - include_router() may wrap a sub-router in a lazy
    container (its real routes live under .original_router.routes) rather
    than flattening it eagerly, depending on version. Recursing through
    whatever nesting shows up is what makes this robust to that, instead of
    assuming one specific internal shape."""
    flattened = []
    for route in routes:
        if hasattr(route, "path") and hasattr(route, "methods"):
            flattened.append(route)
        elif hasattr(route, "original_router"):
            flattened.extend(_flatten_routes(route.original_router.routes))
        elif hasattr(route, "routes"):
            flattened.extend(_flatten_routes(route.routes))
    return flattened


def _api_routes():
    return [route for route in _flatten_routes(app.routes) if route.path.startswith("/api")]


def _count_runs_for_business(client, business_id):
    with client.db_session_factory() as session:
        return session.execute(
            select(func.count()).select_from(AnalysisRun).where(AnalysisRun.business_id == business_id)
        ).scalar()


def _count_members_for_business(client, business_id):
    with client.db_session_factory() as session:
        return session.execute(
            select(func.count()).select_from(BusinessUser).where(BusinessUser.business_id == business_id)
        ).scalar()


def test_business_a_cannot_reach_business_bs_data_through_any_api_route(client, two_tenants):
    _a_business_id, b_business_id, b_customer_id, b_run_id, b_upload_id, b_owner_membership_id = two_tenants

    # Maps a path-param name to "business B's real id for that resource" -
    # an unrecognized name below means a route this test doesn't know how
    # to attack yet, which must fail loudly rather than pass untested.
    id_for_param = {
        "run_id": b_run_id,
        "customer_id": b_customer_id,
        "upload_id": b_upload_id,
        "business_user_id": b_owner_membership_id,
    }

    b_runs_before = _count_runs_for_business(client, b_business_id)
    b_members_before = _count_members_for_business(client, b_business_id)
    routes = _api_routes()
    assert len(routes) >= 13, "expected all Phase 3 + Phase 4 + Phase 8 (team) endpoints to be registered under /api"

    checked = 0
    for route in routes:
        path_params = re.findall(r"\{(\w+)\}", route.path)
        for param in path_params:
            if param not in id_for_param:
                pytest.fail(
                    f"Route {route.path} has path param '{param}' with no known business-B id to "
                    "substitute - add one to id_for_param in test_tenant_isolation.py so this route "
                    "is actually exercised by the isolation test."
                )

        resolved_path = route.path
        for param in path_params:
            resolved_path = resolved_path.replace(f"{{{param}}}", str(id_for_param[param]))

        for method in route.methods - {"HEAD", "OPTIONS"}:
            # A schema-valid-but-meaningless body where one's required, so a
            # 422 (bad body) can never masquerade as "isolation held" - the
            # request must reach the real ownership/tenancy check to count.
            body = BODY_OVERRIDES.get(route.path, {} if method == "POST" else None)
            checked += 1

            # Attack (a): authenticated as A, X-Business-Id header claims B.
            response = client.request(method, resolved_path, headers={"X-Business-Id": str(b_business_id)}, json=body)
            assert response.status_code in (403, 404), (
                f"{method} {resolved_path} with X-Business-Id=B should be 403/404, got "
                f"{response.status_code}: {response.text}"
            )
            assert "Business B" not in response.text
            assert "Bravo Customer" not in response.text

            # Attack (b): A's own business resolves normally, but the path
            # names one of B's resources directly.
            if path_params:
                response = client.request(method, resolved_path, json=body)
                assert response.status_code in (403, 404), (
                    f"{method} {resolved_path} (B's resource id, A's own business) should be 403/404, "
                    f"got {response.status_code}: {response.text}"
                )
                assert "Business B" not in response.text
                assert "Bravo Customer" not in response.text

    assert checked > 0, "no routes were actually exercised - the test would pass vacuously"
    assert _count_runs_for_business(client, b_business_id) == b_runs_before, (
        "an isolation-violating POST /api/runs must not have triggered a real analysis run for B"
    )
    assert _count_members_for_business(client, b_business_id) == b_members_before, (
        "an isolation-violating POST /api/team/invite or PATCH/DELETE /api/team/members/{id} must not "
        "have changed B's actual membership"
    )


def test_business_a_can_still_use_its_own_data_normally(client, two_tenants):
    """The isolation test above only proves attacks fail - this proves the
    dependency isn't just rejecting everything indiscriminately."""
    response = client.get("/api/dashboard/latest")
    assert response.status_code == 200
    assert "Alpha Customer" not in response.text  # dashboard doesn't list names, but just in case
    assert response.json()["total_customers"] == 1
