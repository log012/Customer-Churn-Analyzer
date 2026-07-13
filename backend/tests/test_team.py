"""Team management tests: invite (both the brand-new-user and
existing-user-not-yet-a-member branches), role changes, removal, the
"never leave a business ownerless" guard, and the playbook's explicit new
checkpoint - a viewer's invite/role-change/remove attempts must 403.
Upload/run rejection for viewer already has passing coverage from Phase 3
(test_tenant_isolation.py) and isn't re-tested here.
"""
OWNER = {
    "email": "owner@example.com",
    "password": "correct-horse-battery-staple",
    "full_name": "Owner Person",
    "business_name": "Owner's Shop",
}


def _register_owner(client):
    client.post("/auth/register", json=OWNER)


def _invite(client, email, role, full_name="Invitee"):
    return client.post("/api/team/invite", json={"email": email, "full_name": full_name, "role": role})


def test_owner_can_list_and_invite_a_new_member(client):
    _register_owner(client)
    response = _invite(client, "analyst@example.com", "analyst")
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["temporary_password"] is not None
    assert body["email"] == "analyst@example.com"

    members = client.get("/api/team/members")
    assert members.status_code == 200
    roles = {m["email"]: m["role"] for m in members.json()}
    assert roles == {OWNER["email"]: "owner", "analyst@example.com": "analyst"}


def test_invited_user_can_log_in_with_the_temporary_password(client):
    _register_owner(client)
    temp_password = _invite(client, "viewer@example.com", "viewer").json()["temporary_password"]

    client.cookies.clear()
    login = client.post("/auth/login", json={"email": "viewer@example.com", "password": temp_password})
    assert login.status_code == 200


def test_inviting_an_existing_user_not_yet_a_member_adds_membership_without_temp_password(client):
    _register_owner(client)
    # A second, independent business owned by a different user.
    client.cookies.clear()
    client.post(
        "/auth/register",
        json={
            "email": "shared@example.com",
            "password": "correct-horse-battery-staple",
            "full_name": "Shared Person",
            "business_name": "Their Own Shop",
        },
    )

    client.cookies.clear()
    client.post("/auth/login", json={"email": OWNER["email"], "password": OWNER["password"]})
    response = _invite(client, "shared@example.com", "viewer")

    assert response.status_code == 201, response.text
    assert response.json()["temporary_password"] is None

    members = client.get("/api/team/members").json()
    assert any(m["email"] == "shared@example.com" and m["role"] == "viewer" for m in members)


def test_inviting_someone_already_on_the_team_is_a_conflict(client):
    _register_owner(client)
    _invite(client, "dupe@example.com", "viewer")
    response = _invite(client, "dupe@example.com", "analyst")
    assert response.status_code == 409


def test_viewer_can_list_members_but_cannot_invite_or_change_roles_or_remove(client):
    _register_owner(client)
    temp_password = _invite(client, "viewer@example.com", "viewer").json()["temporary_password"]
    members = client.get("/api/team/members").json()
    viewer_membership_id = next(m["business_user_id"] for m in members if m["email"] == "viewer@example.com")

    client.cookies.clear()
    client.post("/auth/login", json={"email": "viewer@example.com", "password": temp_password})

    assert client.get("/api/team/members").status_code == 200
    assert _invite(client, "someone-else@example.com", "viewer").status_code == 403
    assert client.patch(f"/api/team/members/{viewer_membership_id}", json={"role": "analyst"}).status_code == 403
    assert client.delete(f"/api/team/members/{viewer_membership_id}").status_code == 403


def test_owner_can_change_a_members_role(client):
    _register_owner(client)
    invite = _invite(client, "analyst@example.com", "analyst")
    business_user_id = invite.json()["business_user_id"]

    response = client.patch(f"/api/team/members/{business_user_id}", json={"role": "viewer"})
    assert response.status_code == 200
    assert response.json()["role"] == "viewer"


def test_demoting_the_last_owner_is_rejected(client):
    _register_owner(client)
    members = client.get("/api/team/members").json()
    owner_membership_id = members[0]["business_user_id"]

    response = client.patch(f"/api/team/members/{owner_membership_id}", json={"role": "analyst"})
    assert response.status_code == 400
    assert "at least one owner" in response.json()["detail"]


def test_removing_the_last_owner_is_rejected(client):
    _register_owner(client)
    members = client.get("/api/team/members").json()
    owner_membership_id = members[0]["business_user_id"]

    response = client.delete(f"/api/team/members/{owner_membership_id}")
    assert response.status_code == 400
    assert "at least one owner" in response.json()["detail"]


def test_owner_can_remove_a_non_owner_member(client):
    _register_owner(client)
    invite = _invite(client, "analyst@example.com", "analyst")
    business_user_id = invite.json()["business_user_id"]

    response = client.delete(f"/api/team/members/{business_user_id}")
    assert response.status_code == 200

    members = client.get("/api/team/members").json()
    assert all(m["email"] != "analyst@example.com" for m in members)


def test_a_second_owner_can_remove_the_first_owner(client):
    _register_owner(client)
    _invite(client, "owner2@example.com", "owner")
    members = client.get("/api/team/members").json()
    first_owner_id = next(m["business_user_id"] for m in members if m["email"] == OWNER["email"])

    response = client.delete(f"/api/team/members/{first_owner_id}")
    assert response.status_code == 200


# --- change-password / sessions (auth.py additions) -------------------------


def test_change_password_with_wrong_current_password_is_rejected(client):
    _register_owner(client)
    response = client.post(
        "/auth/change-password", json={"current_password": "totally-wrong", "new_password": "new-password-123"}
    )
    assert response.status_code == 401


def test_change_password_success_revokes_sessions_and_clears_cookies(client):
    _register_owner(client)
    old_refresh_token = client.cookies.get("refresh_token")

    response = client.post(
        "/auth/change-password",
        json={"current_password": OWNER["password"], "new_password": "brand-new-password-456"},
    )
    assert response.status_code == 200

    client.cookies.set("refresh_token", old_refresh_token)
    assert client.post("/auth/refresh").status_code == 401

    client.cookies.clear()
    login = client.post("/auth/login", json={"email": OWNER["email"], "password": "brand-new-password-456"})
    assert login.status_code == 200


def test_sessions_lists_only_this_users_own_sessions_and_marks_current(client):
    _register_owner(client)
    # register() already logs the owner in (one valid session) - don't
    # log in again here, or a second, unrelated session gets issued too.

    client.cookies.clear()
    client.post(
        "/auth/register",
        json={
            "email": "other@example.com",
            "password": "correct-horse-battery-staple",
            "full_name": "Other Person",
            "business_name": "Other Shop",
        },
    )

    client.cookies.clear()
    client.post("/auth/login", json={"email": OWNER["email"], "password": OWNER["password"]})
    # Now owner has 2 valid sessions (one from register, one from this
    # login) - only the current request's own cookie should be flagged.
    sessions = client.get("/auth/sessions").json()
    assert len(sessions) == 2
    assert sum(1 for s in sessions if s["is_current"]) == 1


def test_revoke_session_prevents_further_refresh(client):
    _register_owner(client)
    session_id = client.get("/auth/sessions").json()[0]["id"]

    response = client.delete(f"/auth/sessions/{session_id}")
    assert response.status_code == 200
    assert client.post("/auth/refresh").status_code == 401


def test_revoking_someone_elses_session_is_404(client):
    _register_owner(client)
    client.cookies.clear()
    client.post(
        "/auth/register",
        json={
            "email": "other@example.com",
            "password": "correct-horse-battery-staple",
            "full_name": "Other Person",
            "business_name": "Other Shop",
        },
    )
    other_session_id = client.get("/auth/sessions").json()[0]["id"]

    client.cookies.clear()
    client.post("/auth/login", json={"email": OWNER["email"], "password": OWNER["password"]})
    response = client.delete(f"/auth/sessions/{other_session_id}")
    assert response.status_code == 404


# --- audit log ---------------------------------------------------------------


def test_audit_log_records_invite_and_is_owner_only(client):
    _register_owner(client)
    invite_response = _invite(client, "viewer@example.com", "viewer")
    temp_password = invite_response.json()["temporary_password"]

    response = client.get("/api/team/audit-log")
    assert response.status_code == 200
    actions = [e["action"] for e in response.json()]
    assert "invite_member" in actions

    client.cookies.clear()
    client.post("/auth/login", json={"email": "viewer@example.com", "password": temp_password})
    assert client.get("/api/team/audit-log").status_code == 403


def test_audit_log_records_login_failure(client):
    _register_owner(client)
    client.cookies.clear()
    client.post("/auth/login", json={"email": OWNER["email"], "password": "wrong-password"})

    client.cookies.clear()
    client.post("/auth/login", json={"email": OWNER["email"], "password": OWNER["password"]})
    actions = [e["action"] for e in client.get("/api/team/audit-log").json()]
    assert "login_failed" in actions
