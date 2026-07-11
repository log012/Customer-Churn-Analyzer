"""Auth flow tests (register/login/refresh/logout via a real HTTP client)
plus direct unit tests for get_current_business/require_role - there's no
real protected endpoint yet to exercise those two over HTTP (Phase 3 adds
one), so they're tested as the plain functions they are.
"""
import datetime

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.core import security
from app.core.dependencies import get_current_business, get_db, require_role
from app.db.models import Base, Business, BusinessUser, Role, User
from app.db.session import get_engine, get_session_factory
from app.main import app

REGISTER_PAYLOAD = {
    "email": "asha@example.com",
    "password": "correct-horse-battery-staple",
    "full_name": "Asha Patel",
    "business_name": "Asha's Shop",
}


@pytest.fixture
def client(tmp_path):
    engine = get_engine(f"sqlite:///{tmp_path}/test_auth.db")
    Base.metadata.create_all(engine)
    Session = get_session_factory(engine)

    def _override_get_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(get_db, None)


@pytest.fixture
def db_session(tmp_path):
    """A separate, app-independent session for unit-testing the dependency
    functions directly against hand-built User/BusinessUser rows."""
    engine = get_engine(f"sqlite:///{tmp_path}/test_deps.db")
    Base.metadata.create_all(engine)
    Session = get_session_factory(engine)
    with Session() as session:
        yield session


class _FakeRequest:
    """get_current_business only ever calls request.headers.get(...), so a
    plain object with a dict `.headers` is a faithful enough stand-in
    without needing a real ASGI Request."""

    def __init__(self, headers=None):
        self.headers = headers or {}


# --- HTTP-level auth flow ----------------------------------------------------


def test_register_creates_user_business_and_owner_role(client):
    response = client.post("/auth/register", json=REGISTER_PAYLOAD)
    assert response.status_code == 201
    body = response.json()
    assert body["email"] == REGISTER_PAYLOAD["email"]
    assert "password" not in body and "password_hash" not in body
    assert security.ACCESS_TOKEN_COOKIE_NAME in response.cookies
    assert security.REFRESH_TOKEN_COOKIE_NAME in response.cookies

    me = client.get("/auth/me")
    assert me.status_code == 200
    me_body = me.json()
    assert len(me_body["businesses"]) == 1
    assert me_body["businesses"][0]["role"] == "owner"
    assert me_body["businesses"][0]["business_name"] == REGISTER_PAYLOAD["business_name"]


def test_duplicate_email_is_rejected(client):
    client.post("/auth/register", json=REGISTER_PAYLOAD)
    response = client.post("/auth/register", json=REGISTER_PAYLOAD)
    assert response.status_code == 409


def test_login_success_and_wrong_password(client):
    client.post("/auth/register", json=REGISTER_PAYLOAD)
    client.cookies.clear()

    good = client.post(
        "/auth/login", json={"email": REGISTER_PAYLOAD["email"], "password": REGISTER_PAYLOAD["password"]}
    )
    assert good.status_code == 200
    assert security.ACCESS_TOKEN_COOKIE_NAME in good.cookies

    client.cookies.clear()
    bad = client.post("/auth/login", json={"email": REGISTER_PAYLOAD["email"], "password": "wrong-password"})
    assert bad.status_code == 401


def test_expired_access_token_is_rejected(client):
    register_response = client.post("/auth/register", json=REGISTER_PAYLOAD)
    user_id = register_response.json()["id"]

    expired_token = security.create_access_token(user_id, expires_delta=datetime.timedelta(seconds=-1))
    client.cookies.set(security.ACCESS_TOKEN_COOKIE_NAME, expired_token)

    response = client.get("/auth/me")
    assert response.status_code == 401


def test_refresh_rotates_and_invalidates_the_old_token(client):
    client.post("/auth/register", json=REGISTER_PAYLOAD)
    old_refresh_token = client.cookies.get(security.REFRESH_TOKEN_COOKIE_NAME)

    first = client.post("/auth/refresh")
    assert first.status_code == 200
    new_refresh_token = client.cookies.get(security.REFRESH_TOKEN_COOKIE_NAME)
    assert new_refresh_token != old_refresh_token

    # Reusing the original (now-rotated-away) refresh token must fail.
    client.cookies.set(security.REFRESH_TOKEN_COOKIE_NAME, old_refresh_token)
    second = client.post("/auth/refresh")
    assert second.status_code == 401


def test_logout_clears_session(client):
    client.post("/auth/register", json=REGISTER_PAYLOAD)
    assert client.post("/auth/logout").status_code == 200
    assert client.post("/auth/refresh").status_code == 401


# --- get_current_business / require_role (direct unit tests) ---------------


def _make_user_with_two_businesses(db_session):
    user = User(email="multi@x.com", password_hash="x", full_name="Multi")
    db_session.add(user)
    db_session.flush()

    first, second = Business(name="First"), Business(name="Second")
    db_session.add_all([first, second])
    db_session.flush()

    db_session.add(BusinessUser(user_id=user.id, business_id=first.id, role=Role.owner))
    db_session.add(BusinessUser(user_id=user.id, business_id=second.id, role=Role.viewer))
    db_session.commit()
    return user, first, second


def test_get_current_business_defaults_to_oldest_membership(db_session):
    user, first, _second = _make_user_with_two_businesses(db_session)

    business, role = get_current_business(_FakeRequest(), user=user, db=db_session)

    assert business.id == first.id
    assert role == Role.owner


def test_get_current_business_honors_header_when_user_belongs(db_session):
    user, _first, second = _make_user_with_two_businesses(db_session)

    business, role = get_current_business(
        _FakeRequest({"X-Business-Id": str(second.id)}), user=user, db=db_session
    )

    assert business.id == second.id
    assert role == Role.viewer


def test_get_current_business_rejects_header_for_a_business_the_user_does_not_belong_to(db_session):
    user, _first, _second = _make_user_with_two_businesses(db_session)
    someone_elses_business = Business(name="Not Mine")
    db_session.add(someone_elses_business)
    db_session.commit()

    with pytest.raises(HTTPException) as exc_info:
        get_current_business(
            _FakeRequest({"X-Business-Id": str(someone_elses_business.id)}), user=user, db=db_session
        )

    assert exc_info.value.status_code == 403


def test_require_role_rejects_a_disallowed_role(db_session):
    _user, first, _second = _make_user_with_two_businesses(db_session)
    dependency = require_role(Role.owner, Role.analyst)

    with pytest.raises(HTTPException) as exc_info:
        dependency((first, Role.viewer))

    assert exc_info.value.status_code == 403


def test_require_role_allows_a_permitted_role(db_session):
    _user, first, _second = _make_user_with_two_businesses(db_session)
    dependency = require_role(Role.owner, Role.analyst)

    result = dependency((first, Role.owner))

    assert result == (first, Role.owner)
