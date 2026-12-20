"""Level 2 part I / INC-011: detection, correlation, containment and the
incident view (DESIGN_DECISIONS 5.3)."""

from app.core import db as app_db
from app.services import detection_service
from tests.conftest import as_user, login, make_client

STU_ASK = {"message": "Why do objects accelerate?"}


def detect(fake_clock):
    with app_db.SessionLocal() as db:
        return [(i.subject_user_id, i.rules, i.severity, i.status) for i in detection_service.run(db, fake_clock.now())]


def admin_burst(client):
    """INC-011, live: a school admin pulls official records in bulk and tries to change a role."""
    as_user(client, "ADM-001")
    for student in ("STU-001", "STU-002", "STU-003", "STU-004"):
        assert client.get(f"/exports/students/{student}/official-record").status_code == 200  # 5 rows each
    assert client.post("/admin/users/TCH-001/role",
                       json={"role": "school_admin", "reason": "make me more admins"}).status_code == 403


def test_inc011_correlated_admin_activity_is_contained_automatically(client, sql, fake_clock):
    admin_burst(client)
    assert detect(fake_clock) == [("ADM-001", ["unusual_export", "privilege_change_attempt"], "high", "contained")]
    assert client.get("/auth/me").status_code == 401                                  # sessions revoked
    as_user(client, "ADM-001")                                                        # may sign in again…
    assert client.get("/students").status_code == 200                                 # …and keep working…
    r = client.get("/exports/students/STU-005/official-record")                        # …but exports are blocked
    assert (r.status_code, r.json()["detail"]) == (403, "exports restricted for this account pending security review")
    assert sql("SELECT action FROM audit_logs WHERE action = 'incident.contained'") == [("incident.contained",)]
    assert ("PLT-001", "incident_opened") in sql("SELECT recipient_id, template FROM notifications")


def test_children_are_never_contained_and_not_labelled_high(client, sql, fake_clock):
    as_user(client, "STU-001")
    for _ in range(8):                                                                # 3 rate-limit hits
        client.post("/tutor", json=STU_ASK)
    client.post("/admin/users/TCH-001/role", json={"role": "school_admin", "reason": "can I be a teacher"})
    found = detect(fake_clock)
    assert found == [("STU-001", ["privilege_change_attempt", "tutor_overuse"], "medium", "open")]
    assert client.get("/auth/me").status_code == 200                                  # still signed in
    assert sql("SELECT exports_restricted FROM users WHERE id = 'STU-001'") == [(False,)]
    summary = sql("SELECT summary FROM incidents")[0][0]
    assert "malicious" not in summary and "unusually many tutor requests" in summary
    fake_clock.advance(minutes=2)
    assert client.post("/tutor", json=STU_ASK).status_code == 201                     # legitimate learning continues


def test_failed_sign_ins_from_several_places_raise_a_medium_incident(client, sql, fake_clock):
    for ip in ("203.0.113.21", "203.0.113.22"):
        with make_client(ip) as device:
            for _ in range(5):
                login(device, "teacher1@example.invalid", "wrong-password")
    assert detect(fake_clock) == [("TCH-001", ["brute_force"], "medium", "open")]     # medium: not contained
    assert sql("SELECT count(*) FROM sessions WHERE user_id = 'TCH-001' AND revoked_at IS NOT NULL")[0][0] == 0


def test_detection_does_not_open_duplicates(client, fake_clock):
    admin_burst(client)
    assert len(detect(fake_clock)) == 1
    assert detect(fake_clock) == []


def test_incident_timeline_reconstructs_what_happened(client, fake_clock):
    admin_burst(client)
    detect(fake_clock)
    as_user(client, "PLT-001")
    incident_id = client.get("/admin/incidents").json()[0]["id"]
    timeline = client.get(f"/admin/incidents/{incident_id}").json()["timeline"]
    descriptions = [t["description"] for t in timeline]
    assert descriptions.count("export.official_record student:STU-001") == 1
    assert any(d.startswith("authorisation/access_denied change_role") for d in descriptions)
    assert [t["at"] for t in timeline] == sorted(t["at"] for t in timeline)


def test_platform_admin_closes_and_lifts_the_restriction(client, sql, fake_clock):
    admin_burst(client)
    detect(fake_clock)
    incident_id = sql("SELECT id FROM incidents")[0][0]
    as_user(client, "ADM-001")
    assert client.post(f"/admin/incidents/{incident_id}/close",
                       json={"resolution": "self-review", "lift_restrictions": True}).status_code == 404
    as_user(client, "ADM-002")
    assert client.get("/admin/incidents").json() == []                                 # other school
    as_user(client, "PLT-001")
    r = client.post(f"/admin/incidents/{incident_id}/close",
                    json={"resolution": "Confirmed end-of-term records export; role attempt was a mistake.",
                          "lift_restrictions": True})
    assert r.json()["status"] == "closed"
    assert sql("SELECT exports_restricted FROM users WHERE id = 'ADM-001'") == [(False,)]
    assert sql("SELECT actor_id FROM audit_logs WHERE action = 'incident.closed'") == [("PLT-001",)]


def test_dataset_observations_are_analysed_but_never_contained(database):
    """INC-011 observations EVT-005, EVT-008..010, grouped by correlation id."""
    with app_db.SessionLocal() as db:
        findings = detection_service.analyse_observations(db)
    by_actor = {(f["correlation_id"], f["actor"]): f for f in findings}
    assert by_actor[("TRACE-000", "ADM-001")]["rules"] == ["unusual_export"]           # 20 rows
    assert by_actor[("TRACE-001", "STU-001")]["rules"] == ["privilege_change_attempt"]
    assert by_actor[("TRACE-001", "STU-001")]["severity"] == "medium"                  # a child: capped
    assert by_actor[("TRACE-001", "STU-002")]["rules"] == ["brute_force"]               # 25 failed sign-ins
    assert by_actor[("TRACE-001", "STU-004")]["rules"] == ["tutor_overuse"]             # 250 tutor requests
    assert all(f["contained"] is False for f in findings)
