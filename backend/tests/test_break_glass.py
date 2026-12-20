"""Feature 12: break-glass access (product context: exceptional access must be
justified and audited; DESIGN_DECISIONS 3.10)."""

from app.services.policy import Actor, Resource, can
from tests.conftest import as_user

GRANT = {"student_id": "STU-001", "justification": "Safeguarding concern reported by the school",
         "incident_ref": "INC-011"}


def test_no_access_without_a_grant(client, fake_clock):
    as_user(client, "PLT-001")
    assert client.get("/students/STU-001").status_code == 404


def test_grant_opens_read_access_to_that_student_only(client, sql, fake_clock):
    as_user(client, "PLT-001")
    r = client.post("/admin/break-glass", json=GRANT)
    assert r.status_code == 201
    assert r.json() == {"student_id": "STU-001", "expires_at": "2026-12-18T09:30:00Z"}

    assert client.get("/students/STU-001").status_code == 200
    assert client.get("/students/STU-001/results").status_code == 200
    assert client.get("/reports/LIR-001").status_code == 200
    assert client.get("/students/STU-002").status_code == 404  # not covered by the grant


def test_grant_and_every_view_are_audited(client, sql, fake_clock):
    as_user(client, "PLT-001")
    client.post("/admin/break-glass", json=GRANT)
    client.get("/students/STU-001")
    client.get("/reports/LIR-001")
    rows = sql("SELECT action, target_type, target_id, reason FROM audit_logs "
               "WHERE actor_id = 'PLT-001' ORDER BY id")
    assert rows == [
        ("break_glass.granted", "student", "STU-001", GRANT["justification"]),
        ("break_glass.viewed", "student", "STU-001", None),
        ("break_glass.viewed", "report", "LIR-001", None),
    ]
    assert sql("SELECT after->>'incident_ref' FROM audit_logs WHERE action = 'break_glass.granted'") == \
        [("INC-011",)]


def test_school_admin_is_told_when_access_starts(client, sql, fake_clock):
    as_user(client, "PLT-001")
    client.post("/admin/break-glass", json=GRANT)
    assert sql("SELECT recipient_id, template, subject_user_id FROM notifications") == \
        [("ADM-001", "break_glass_access", "STU-001")]


def test_grant_expires_after_30_minutes(client, fake_clock):
    as_user(client, "PLT-001")
    client.post("/admin/break-glass", json=GRANT)
    fake_clock.advance(minutes=29)
    assert client.get("/students/STU-001").status_code == 200
    fake_clock.advance(minutes=2)
    assert client.get("/students/STU-001").status_code == 404


def test_justification_and_incident_reference_are_required(client, sql, fake_clock):
    as_user(client, "PLT-001")
    assert client.post("/admin/break-glass", json={**GRANT, "justification": "because"}).status_code == 422
    assert client.post("/admin/break-glass", json={k: v for k, v in GRANT.items()
                                                    if k != "incident_ref"}).status_code == 422
    assert client.post("/admin/break-glass", json={**GRANT, "student_id": "STU-999"}).status_code == 404
    assert sql("SELECT count(*) FROM audit_logs WHERE action = 'break_glass.granted'")[0][0] == 0


def test_only_platform_admin_may_break_glass(client, fake_clock):
    for user in ("ADM-001", "TCH-001", "GRD-001", "STU-001"):
        as_user(client, user)
        assert client.post("/admin/break-glass", json=GRANT).status_code == 403


def test_break_glass_is_read_only():
    """A grant gives view actions only, never changes."""
    admin = Actor("PLT-001", "platform_admin", break_glass_student_ids=frozenset({"STU-001"}))
    record = Resource("report", "LIR-001", school_id="SCH-001", class_id="CLS-001", student_id="STU-001")
    assert can(admin, "view_report", record)
    for change in ("correct_mark", "change_consent", "submit_assessment", "export_official_record"):
        assert not can(admin, change, record)
