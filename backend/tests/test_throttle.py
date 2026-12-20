"""Feature 3: login throttling (brief part A: repeated invalid logins are controlled)."""

from app.services.throttle_service import ACCOUNT_LIMIT, IP_LIMIT
from tests.conftest import CLIENT_IP, login, make_client

STUDENT = "learner01@example.invalid"  # STU-001, verified guardian GRD-001


def fail(client, email=STUDENT, times=ACCOUNT_LIMIT):
    for _ in range(times):
        assert login(client, email, "wrong-password").status_code == 401


def test_repeated_failures_trigger_cooldown_even_with_correct_password(client, sql, fake_clock):
    fail(client)
    r = login(client, STUDENT)  # correct password, but throttled
    assert r.status_code == 429
    assert r.json() == {"detail": "too many attempts, try again later"}
    assert r.headers["retry-after"] == "900"
    assert sql("SELECT count(*) FROM sessions")[0][0] == 0  # nothing was created
    events = dict(sql("SELECT event_type, count(*) FROM security_events WHERE source = 'live' GROUP BY 1"))
    assert events == {"login_failed": ACCOUNT_LIMIT, "login_throttled": 1}


def test_cooldown_ends_after_the_window(client, fake_clock):
    fail(client)
    assert login(client, STUDENT).status_code == 429
    fake_clock.advance(minutes=16)
    assert login(client, STUDENT).status_code == 200


def test_waiting_is_enough_throttled_attempts_do_not_extend_cooldown(client, fake_clock):
    fail(client)
    for _ in range(10):
        fake_clock.advance(minutes=1)
        assert login(client, STUDENT, "wrong-password").status_code == 429
    fake_clock.advance(minutes=6)  # 16 minutes after the last real failure
    assert login(client, STUDENT).status_code == 200


def test_security_events_hold_no_plain_email(client, sql, fake_clock):
    fail(client, times=1)
    row = sql("SELECT identifier_hash, host(ip_address), actor_id, category "
              "FROM security_events WHERE source = 'live'")[0]
    identifier, ip, actor, category = row
    assert STUDENT not in identifier and len(identifier) == 64  # HMAC-SHA256 hex
    assert (ip, actor, category) == (CLIENT_IP, "STU-001", "authentication")


def test_unknown_email_is_throttled_the_same_way(client, fake_clock):
    """No account enumeration: throttling behaves identically for unknown emails."""
    fail(client, "nobody@example.invalid")
    assert login(client, "nobody@example.invalid").status_code == 429


def test_other_ip_is_not_blocked_by_one_ips_failures(client, fake_clock):
    """An attacker elsewhere cannot lock the child out of their own device."""
    fail(client)
    with make_client("203.0.113.99") as own_device:
        assert login(own_device, STUDENT).status_code == 200


def test_one_ip_guessing_many_accounts_is_throttled(client, fake_clock):
    for n in range(IP_LIMIT):
        assert login(client, f"guess{n}@example.invalid", "x").status_code == 401
    assert login(client, "teacher1@example.invalid").status_code == 429


def test_guardian_notified_once_when_cooldown_starts(client, sql, fake_clock):
    fail(client)
    for _ in range(3):
        login(client, STUDENT, "wrong-password")  # throttled, no extra notifications
    rows = sql("SELECT recipient_id, template, subject_user_id FROM notifications")
    assert rows == [("GRD-001", "login_cooldown", "STU-001")]


def test_no_guardian_notification_for_staff_accounts(client, sql, fake_clock):
    fail(client, "teacher1@example.invalid")
    assert sql("SELECT count(*) FROM notifications")[0][0] == 0


def test_successful_login_is_recorded(client, sql, fake_clock):
    login(client, STUDENT)
    assert sql("SELECT event_type, actor_id FROM security_events WHERE source = 'live'") == \
        [("login_succeeded", "STU-001")]
