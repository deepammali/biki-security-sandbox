"""Features 31 and 33: request size and rate limits; categorised security
events (brief F: malformed, excessive and oversized requests)."""

from app.api import limits
from tests.conftest import as_user, make_client


def test_oversized_json_body_is_refused(client):
    r = client.post("/auth/login", content=b'{"email": "' + b"a" * (1024 * 1024) + b'"}',
                    headers={"content-type": "application/json"})
    assert (r.status_code, r.json()) == (413, {"detail": "request too large"})


def test_body_without_declared_length_is_still_cut_off(client):
    def stream():  # chunked transfer: no Content-Length header at all
        for _ in range(20):
            yield b"x" * (100 * 1024)
    r = client.post("/auth/login", content=stream(), headers={"content-type": "application/json"})
    assert r.status_code == 413


def test_excess_requests_from_one_ip_are_rate_limited(client, sql, monkeypatch, fake_clock):
    monkeypatch.setattr(limits, "RATE_LIMIT", 5)
    codes = [client.get("/auth/me").status_code for _ in range(8)]
    assert codes == [401] * 5 + [429] * 3
    r = client.get("/auth/me")
    assert int(r.headers["retry-after"]) <= 61
    assert sql("SELECT category, event_type, host(ip_address) FROM security_events "
               "WHERE event_type = 'rate_limited'") == [("abuse", "rate_limited", "203.0.113.10")]  # one per window
    with make_client("203.0.113.99") as other:
        assert other.get("/auth/me").status_code == 401  # other clients unaffected
    fake_clock.advance(seconds=61)
    assert client.get("/auth/me").status_code == 401   # window passed


def test_integrity_failures_are_recorded_as_integrity_events(client, sql, fake_clock):
    as_user(client, "STU-001")
    client.post("/assessments/ASM-001/submissions",
                json={"logical_request_id": "REQ-SUB-001", "answers": {"ASM-001-Q1": "C"}})  # conflicts with SUB-001
    client.post("/assessments/ASM-001/submissions",
                json={"logical_request_id": "REQ-NEW", "answers": {"ASM-001-Q1": "B"}})      # third attempt
    as_user(client, "TCH-001")
    client.post("/submissions/SUB-001/corrections",
                json={"official_score": 60, "reason": "stale version test", "expected_version": 9})
    rows = sql("SELECT category, event_type FROM security_events "
               "WHERE category = 'integrity' AND source = 'live' ORDER BY id")
    assert rows == [("integrity", "conflicting_submission"), ("integrity", "attempt_limit_reached"),
                    ("integrity", "stale_correction")]


def test_each_failure_kind_has_its_own_category(client, sql, fake_clock):
    client.post("/auth/login", json={"email": "learner01@example.invalid", "password": "wrong"})
    as_user(client, "STU-001")
    client.get("/reports/LIR-011")
    categories = {c for (c,) in sql("SELECT DISTINCT category FROM security_events WHERE source = 'live'")}
    assert {"authentication", "authorisation"} <= categories
