"""Feature 18: role-limited exports (brief C: an educator attempts to export
unnecessary student information; INC-011 export signals)."""

from tests.conftest import as_user

MINIMAL = {"class_id": "CLS-001", "fields": ["student_id", "display_name", "official_scores"]}


def test_teacher_exports_minimal_fields_for_own_class(client, sql, fake_clock):
    as_user(client, "TCH-001")
    r = client.post("/exports/class", json=MINIMAL)
    assert r.status_code == 200
    rows = r.json()["rows"]
    assert len(rows) == 5 and set(rows[0]) == {"student_id", "display_name", "official_scores"}
    assert "email" not in r.text and "answers" not in r.text and "age_band" not in r.text
    assert sql("SELECT actor_id, target_id, after FROM audit_logs WHERE action = 'export.class'") == \
        [("TCH-001", "CLS-001", {"fields": ["display_name", "official_scores", "student_id"], "rows": 5})]


def test_unnecessary_fields_refuse_the_whole_export_and_are_recorded(client, sql, fake_clock):
    as_user(client, "TCH-001")
    r = client.post("/exports/class", json={**MINIMAL, "fields": ["student_id", "email", "age_band"]})
    assert (r.status_code, r.json()["detail"]) == (403, "fields not allowed in an export: age_band, email")
    assert "learner" not in r.text  # no data at all
    assert sql("SELECT category, event_type, actor_id FROM security_events WHERE event_type = 'export_rejected'") \
        == [("privacy", "export_rejected", "TCH-001")]
    assert sql("SELECT count(*) FROM audit_logs WHERE action = 'export.class'")[0][0] == 0


def test_teacher_cannot_export_another_class(client, fake_clock):
    as_user(client, "TCH-001")
    assert client.post("/exports/class", json={**MINIMAL, "class_id": "CLS-002"}).status_code == 404


def test_school_admin_downloads_official_record(client, sql, fake_clock):
    as_user(client, "ADM-001")
    r = client.get("/exports/students/STU-001/official-record")
    assert r.status_code == 200
    assert r.headers["content-disposition"] == 'attachment; filename="official-record-STU-001.json"'
    record = r.json()
    assert (record["student_id"], record["school_id"]) == ("STU-001", "SCH-001")
    assert [x["submission_id"] for x in record["results"]][:1] == ["SUB-001"] and len(record["results"]) == 5
    assert "answers" not in r.text and "tutor" not in r.text
    assert sql("SELECT actor_id, target_id FROM audit_logs WHERE action = 'export.official_record'") == \
        [("ADM-001", "STU-001")]


def test_official_record_is_school_admin_only_and_own_school(client, fake_clock):
    for user in ("TCH-001", "GRD-001", "STU-001", "PLT-001", "ADM-002"):
        as_user(client, user)
        assert client.get("/exports/students/STU-001/official-record").status_code == 404
