"""Feature 7: no API response may be cached (brief part A, INC-006)."""

from tests.conftest import login


def test_protected_and_error_responses_are_not_cacheable(client, fake_clock):
    responses = [
        client.get("/auth/me"),                      # 401
        login(client, "learner01@example.invalid"),  # 200 with Set-Cookie
        client.get("/auth/me"),                      # 200 with identity
        client.post("/auth/logout"),                 # 204
    ]
    assert [r.status_code for r in responses] == [401, 200, 200, 204]
    for r in responses:
        assert r.headers["cache-control"] == "no-store"
        assert r.headers["pragma"] == "no-cache"
