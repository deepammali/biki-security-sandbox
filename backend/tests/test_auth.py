"""Features 1, 2, 6: login, sessions, logout (brief part A). Real API + real PostgreSQL."""

from fastapi.testclient import TestClient

import app.main
from app.api.deps import COOKIE_NAME, CSRF_HEADER
from app.services.auth_service import hash_token
from tests.conftest import login

STUDENT = "learner01@example.invalid"  # STU-001
STUDENT_2 = "learner02@example.invalid"  # STU-002
TEACHER = "teacher1@example.invalid"  # TCH-001


def test_login_success_creates_hashed_session(client, sql, fake_clock):
    r = login(client, STUDENT)
    assert r.status_code == 200
    assert r.json() == {"id": "STU-001", "role": "student"}

    cookie = r.headers["set-cookie"]
    assert "HttpOnly" in cookie and "Secure" in cookie and "SameSite=strict" in cookie

    token = client.cookies[COOKIE_NAME]
    rows = sql("SELECT token_hash, expires_at, created_at FROM sessions WHERE user_id = 'STU-001'")
    assert len(rows) == 1
    stored_hash, expires_at, created_at = rows[0]
    assert bytes(stored_hash) == hash_token(token)  # only the hash is stored
    assert token.encode() != bytes(stored_hash)
    assert (expires_at - created_at).total_seconds() == 8 * 3600  # student lifetime


def test_role_sets_session_lifetime(client, sql, fake_clock):
    login(client, TEACHER)
    (lifetime,) = sql("SELECT expires_at - created_at FROM sessions WHERE user_id = 'TCH-001'")[0]
    assert lifetime.total_seconds() == 3 * 3600


def test_wrong_password_and_unknown_email_look_the_same(client, sql):
    wrong = login(client, STUDENT, "wrong-password")
    unknown = login(client, "nobody@example.invalid")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json() == {"detail": "invalid email or password"}
    assert sql("SELECT count(*) FROM sessions")[0][0] == 0
    assert COOKIE_NAME not in client.cookies


def test_email_is_case_insensitive(client):
    assert login(client, STUDENT.upper()).status_code == 200


def test_disabled_account_cannot_log_in(client, sql):
    sql("UPDATE users SET status = 'disabled' WHERE id = 'STU-001'")
    r = login(client, STUDENT)
    assert r.status_code == 401
    assert r.json()["detail"] == "invalid email or password"


def test_client_cannot_choose_its_role(client, sql):
    """Impersonation attempt: an extra 'role' field is rejected, not ignored."""
    r = client.post("/auth/login", json={"email": STUDENT, "password": "x", "role": "teacher"})
    assert r.status_code == 422
    assert sql("SELECT count(*) FROM sessions")[0][0] == 0


def test_state_change_without_csrf_header_is_refused(client):
    r = client.post("/auth/login", json={"email": STUDENT, "password": "x"},
                    headers={"X-BIKI-CSRF": ""})
    assert r.status_code == 403


def test_logout_revokes_session_server_side(client, sql, fake_clock):
    login(client, STUDENT)
    token = client.cookies[COOKIE_NAME]

    assert client.post("/auth/logout").status_code == 204
    assert sql("SELECT revoked_at IS NOT NULL FROM sessions WHERE user_id = 'STU-001'")[0][0]

    # Replaying the old token (e.g. a copied cookie) no longer works.
    client.cookies.set(COOKIE_NAME, token, domain="testserver")
    assert client.post("/auth/logout").status_code == 401


def test_new_login_in_same_browser_revokes_previous_session(client, sql, fake_clock):
    """INC-006: student 1 leaves without logging out; student 2 signs in."""
    login(client, STUDENT)
    login(client, STUDENT_2)
    rows = dict(sql("SELECT user_id, revoked_at IS NOT NULL FROM sessions"))
    assert rows == {"STU-001": True, "STU-002": False}


def test_me_returns_identity_from_session_only(client, fake_clock):
    assert client.get("/auth/me").status_code == 401
    login(client, STUDENT)
    assert client.get("/auth/me").json() == {"id": "STU-001", "role": "student"}


def test_idle_session_expires_but_activity_keeps_it_alive(client, fake_clock):
    login(client, STUDENT)
    fake_clock.advance(minutes=25)
    assert client.get("/auth/me").status_code == 200  # activity resets the idle timer
    fake_clock.advance(minutes=25)
    assert client.get("/auth/me").status_code == 200
    fake_clock.advance(minutes=31)
    assert client.get("/auth/me").status_code == 401  # idle for over 30 minutes


def test_absolute_lifetime_ends_an_active_session(client, fake_clock):
    """A guardian session ends after 1 hour even while in use."""
    login(client, "guardian1@example.invalid")
    for _ in range(2):
        fake_clock.advance(minutes=20)
        assert client.get("/auth/me").status_code == 200
    fake_clock.advance(minutes=20)
    assert client.get("/auth/me").status_code == 401


def test_sign_out_everywhere_ends_sessions_on_every_device(client, sql, fake_clock):
    """Feature 2: one device signs out everywhere; the other device's token dies too."""
    with TestClient(app.main.app, base_url="https://testserver", headers={CSRF_HEADER: "1"}) as phone:
        login(client, STUDENT)
        login(phone, STUDENT)
        login(phone, STUDENT_2)  # another user's session must not be touched
        login(phone, STUDENT)
        assert sql("SELECT count(*) FROM sessions WHERE user_id = 'STU-001' AND revoked_at IS NULL")[0][0] == 2

        assert client.post("/auth/logout-all").status_code == 204
        assert sql("SELECT count(*) FROM sessions WHERE user_id = 'STU-001' AND revoked_at IS NULL")[0][0] == 0
        assert phone.get("/auth/me").status_code == 401
        assert client.get("/auth/me").status_code == 401
        # STU-002's session was revoked earlier by the shared-browser rule, not by this call.
        assert sql("SELECT count(*) FROM sessions WHERE user_id = 'STU-002'")[0][0] == 1


def test_sign_out_everywhere_requires_a_session(client):
    assert client.post("/auth/logout-all").status_code == 401
