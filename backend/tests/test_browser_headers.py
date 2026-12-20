"""Feature 28: CORS allowlist and security headers (brief part E)."""

from app.core import config

EVIL = "https://evil.example.invalid"


def test_preflight_from_the_frontend_origin_is_allowed(client):
    r = client.options("/auth/login", headers={"Origin": config.FRONTEND_ORIGIN,
                                               "Access-Control-Request-Method": "POST",
                                               "Access-Control-Request-Headers": "content-type,x-biki-csrf"})
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == config.FRONTEND_ORIGIN
    assert r.headers["access-control-allow-credentials"] == "true"
    assert "x-biki-csrf" in r.headers["access-control-allow-headers"].lower()


def test_other_origins_get_no_cors_permission(client):
    """A malicious site cannot send the CSRF header or read responses."""
    pre = client.options("/auth/login", headers={"Origin": EVIL, "Access-Control-Request-Method": "POST",
                                                 "Access-Control-Request-Headers": "x-biki-csrf"})
    assert pre.status_code == 400
    assert "access-control-allow-origin" not in pre.headers
    r = client.get("/auth/me", headers={"Origin": EVIL})
    assert "access-control-allow-origin" not in r.headers


def test_security_headers_on_every_api_response(client):
    for r in (client.get("/auth/me"), client.post("/auth/login", json={"email": "x@example.invalid",
                                                                        "password": "y"})):
        assert r.headers["x-content-type-options"] == "nosniff"
        assert r.headers["x-frame-options"] == "DENY"
        assert r.headers["referrer-policy"] == "no-referrer"
        assert r.headers["content-security-policy"].startswith("default-src 'none'")
        assert "frame-ancestors 'none'" in r.headers["content-security-policy"]


def test_api_docs_get_a_policy_that_lets_them_render(client):
    csp = client.get("/docs").headers["content-security-policy"]
    assert "https://cdn.jsdelivr.net" in csp and "frame-ancestors 'none'" in csp
