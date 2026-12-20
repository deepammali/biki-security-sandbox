"""Feature 20: erasure — request, export, then pseudonymise (brief C; 1.17a-b)."""

from tests.conftest import as_user, login, make_client

REASON = {"reason": "family moving abroad"}


def test_guardian_requests_erasure_and_school_is_told(client, sql, fake_clock):
    as_user(client, "GRD-001")
    assert client.post("/students/STU-001/erasure-request", json=REASON).status_code == 202
    assert sql("SELECT actor_id, reason FROM audit_logs WHERE action = 'erasure.requested'") == \
        [("GRD-001", "family moving abroad")]
    assert sql("SELECT recipient_id, template FROM notifications") == [("ADM-001", "erasure_request")]
    assert sql("SELECT status FROM users WHERE id = 'STU-001'") == [("active",)]  # nothing deleted yet


def test_erase_requires_a_recent_official_record_export(client, sql, fake_clock):
    as_user(client, "ADM-001")
    r = client.post("/admin/students/STU-001/erase", json=REASON)
    assert (r.status_code, r.json()["detail"]) == (409, "export the official record first (within 24 hours)")
    client.get("/exports/students/STU-001/official-record")
    fake_clock.advance(hours=25)  # export is too old now
    as_user(client, "ADM-001")
    assert client.post("/admin/students/STU-001/erase", json=REASON).status_code == 409


def test_export_then_erase_removes_data_and_pseudonymises(client, sql, fake_clock):
    with make_client() as learner:
        as_user(learner, "STU-001")
        as_user(client, "ADM-001")
        client.get("/exports/students/STU-001/official-record")
        r = client.post("/admin/students/STU-001/erase", json=REASON)
        assert r.status_code == 200
        assert r.json()["deleted"]["submissions"] == 5
        assert learner.get("/auth/me").status_code == 401                         # sessions revoked
        assert login(learner, "learner01@example.invalid").status_code == 401     # cannot sign in

    for table in ("submissions", "learning_reports", "ai_interactions"):
        assert sql(f"SELECT count(*) FROM {table} WHERE student_id = 'STU-001'")[0][0] == 0
    user = sql("SELECT email, status, password_hash FROM users WHERE id = 'STU-001'")[0]
    assert user == ("erased-stu-001@erased.invalid", "erased", "erased")
    assert sql("SELECT display_name, age_band FROM students WHERE user_id = 'STU-001'") == \
        [("Erased student", "erased")]
    assert sql("SELECT count(*) FROM consents WHERE student_id = 'STU-001'")[0][0] == 1  # proof kept
    proof = sql("SELECT actor_id, after->>'submissions' FROM audit_logs WHERE action = 'erasure.completed'")
    assert proof == [("ADM-001", "5")]
    assert "learner01" not in str(sql("SELECT * FROM audit_logs WHERE target_id = 'STU-001'"))


def test_erased_student_is_invisible_everywhere(client, sql, fake_clock):
    as_user(client, "ADM-001")
    client.get("/exports/students/STU-001/official-record")
    client.post("/admin/students/STU-001/erase", json=REASON)
    assert client.get("/students/STU-001").status_code == 404
    assert "STU-001" not in [s["id"] for s in client.get("/students").json()]
    assert client.post("/admin/students/STU-001/erase", json=REASON).status_code == 404  # already erased
    as_user(client, "GRD-001")
    assert [c["student"]["id"] for c in client.get("/guardian/summary").json()] == ["STU-017"]
    as_user(client, "TCH-001")
    assert len(client.get("/students").json()) == 4


def test_only_the_students_school_admin_can_erase(client, sql, fake_clock):
    for user in ("TCH-001", "GRD-001", "PLT-001", "ADM-002"):
        as_user(client, user)
        assert client.post("/admin/students/STU-001/erase", json=REASON).status_code == 404
    assert sql("SELECT status FROM users WHERE id = 'STU-001'") == [("active",)]
