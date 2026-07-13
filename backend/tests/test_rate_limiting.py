"""Rate limiting on /auth/login and /auth/register: capped per IP via
slowapi, returning a friendly plain-English message once exceeded.
"""
REGISTER_PAYLOAD = {
    "email": "rate-limit-test@example.com",
    "password": "correct-horse-battery-staple",
    "full_name": "Rate Limit Tester",
    "business_name": "Rate Limit Co",
}


def test_login_is_rate_limited_after_5_attempts_per_minute(client):
    client.post("/auth/register", json=REGISTER_PAYLOAD)
    client.cookies.clear()

    wrong_login = {"email": REGISTER_PAYLOAD["email"], "password": "wrong-password"}
    for _ in range(5):
        response = client.post("/auth/login", json=wrong_login)
        assert response.status_code == 401

    sixth = client.post("/auth/login", json=wrong_login)
    assert sixth.status_code == 429
    assert "Too many attempts" in sixth.json()["detail"]


def test_register_is_rate_limited_after_5_attempts_per_minute(client):
    for i in range(5):
        client.post(
            "/auth/register",
            json={**REGISTER_PAYLOAD, "email": f"rate-limit-register-{i}@example.com"},
        )
        client.cookies.clear()

    sixth = client.post(
        "/auth/register", json={**REGISTER_PAYLOAD, "email": "rate-limit-register-6@example.com"}
    )
    assert sixth.status_code == 429
    assert "Too many attempts" in sixth.json()["detail"]
