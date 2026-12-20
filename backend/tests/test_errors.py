"""Feature 32: safe error responses (brief F)."""

import logging

from fastapi.testclient import TestClient

import app.main
from app.api.deps import CSRF_HEADER
from app.services import records_service
from tests.conftest import as_user


def test_validation_errors_never_echo_the_submitted_value(client):
    secret = "MySecret!" * 40
    r = client.post("/auth/login", json={"email": "x@example.invalid", "password": secret})
    assert r.status_code == 422
    assert "MySecret" not in r.text
    assert r.json()["detail"] == [{"loc": ["body", "password"], "type": "string_too_long",
                                   "msg": "String should have at most 256 characters"}]


def test_malformed_json_is_rejected_cleanly(client):
    r = client.post("/auth/login", content=b"{not json", headers={"content-type": "application/json"})
    assert r.status_code == 422 and "not json" not in r.text


def test_unexpected_errors_reveal_nothing_but_an_id(database, monkeypatch, caplog, fake_clock):
    def boom(*args, **kwargs):
        raise RuntimeError("connection string postgresql://biki_app:secret@db/biki")
    monkeypatch.setattr(records_service, "get_student", boom)
    with TestClient(app.main.app, base_url="https://testserver", headers={CSRF_HEADER: "1"},
                    raise_server_exceptions=False) as client:
        as_user(client, "TCH-001")
        with caplog.at_level(logging.ERROR):
            r = client.get("/students/STU-001")
    assert r.status_code == 500
    body = r.json()
    assert body["detail"] == "internal error" and len(body["error_id"]) == 12
    assert "postgresql" not in r.text and "secret" not in r.text and "Traceback" not in r.text
    assert any(body["error_id"] in rec.getMessage() for rec in caplog.records)  # findable in the server log


def test_status_codes_distinguish_failure_kinds(client, fake_clock):
    assert client.get("/auth/me").status_code == 401                            # authentication
    as_user(client, "STU-001")
    assert client.get("/reports/LIR-011").status_code == 404                   # authorisation (record)
    assert client.post("/admin/teachers", json={"email": "a@example.invalid",
                                                "display_name": "A"}).status_code == 403  # authorisation (role)
    assert client.post("/assessments/ASM-001/submissions",
                       json={"logical_request_id": "R", "answers": {"ASM-001-Q1": "B"}}).status_code == 409  # integrity
