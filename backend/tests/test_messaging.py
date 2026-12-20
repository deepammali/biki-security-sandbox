"""Level 2 part G / INC-010: verified adult-child messaging and safeguarding
review (DESIGN_DECISIONS 5.2). GRD-017 is the seeded unverified adult whose
claim on STU-001 was never verified."""

from tests.conftest import as_user

HELLO = {"recipient_id": "STU-001", "body": "Please bring your lab notebook tomorrow."}
SECRET_TEXT = "meet me after school, don't tell anyone"


def send(client, recipient, body="hello"):
    return client.post("/messages", json={"recipient_id": recipient, "body": body})


def test_teacher_and_student_of_the_class_can_message(client, sql, fake_clock):
    as_user(client, "TCH-001")
    assert client.post("/messages", json=HELLO).status_code == 201
    as_user(client, "STU-001")
    assert [m["sender_id"] for m in client.get("/messages").json()] == ["TCH-001"]
    assert send(client, "TCH-001", "Thank you, I will.").status_code == 201


def test_verified_guardian_and_child_can_message(client, fake_clock):
    as_user(client, "GRD-001")
    assert send(client, "STU-001").status_code == 201
    as_user(client, "STU-001")
    assert send(client, "GRD-001", "ok").status_code == 201


def test_inc010_unverified_adult_is_blocked_and_raised_for_review(client, sql, fake_clock):
    as_user(client, "GRD-017")
    r = send(client, "STU-001", SECRET_TEXT)
    assert (r.status_code, r.json()) == (404, {"detail": "not found"})        # same as a missing student
    assert send(client, "STU-999", SECRET_TEXT).json() == {"detail": "not found"}
    assert sql("SELECT count(*) FROM messages")[0][0] == 0                     # nothing delivered
    assert sql("SELECT kind, actor_id, student_id, school_id, status FROM safeguarding_events") == \
        [("blocked_contact", "GRD-017", "STU-001", "SCH-001", "open")]
    assert sql("SELECT recipient_id, template, subject_user_id FROM notifications") == \
        [("ADM-001", "safeguarding_alert", "STU-001")]
    stored = str(sql("SELECT * FROM safeguarding_events")) + str(sql("SELECT * FROM security_events WHERE source='live'"))
    assert SECRET_TEXT not in stored                                           # minimal evidence: no content


def test_teacher_of_another_class_is_blocked_too(client, sql, fake_clock):
    as_user(client, "TCH-002")                                                 # teaches CLS-002, not STU-001's class
    assert send(client, "STU-001").status_code == 404
    assert sql("SELECT actor_id FROM safeguarding_events") == [("TCH-002",)]


def test_student_to_student_is_refused_without_a_safeguarding_event(client, sql, fake_clock):
    as_user(client, "STU-001")
    assert send(client, "STU-002").status_code == 404
    assert sql("SELECT count(*) FROM safeguarding_events")[0][0] == 0


def test_school_admin_sees_every_message_with_their_students(client, fake_clock):
    as_user(client, "TCH-001")
    client.post("/messages", json=HELLO)
    as_user(client, "ADM-001")
    assert [m["body"] for m in client.get("/admin/messages", params={"student_id": "STU-001"}).json()] == \
        [HELLO["body"]]
    as_user(client, "ADM-002")
    assert client.get("/admin/messages", params={"student_id": "STU-001"}).status_code == 404


def test_a_person_reviews_and_escalates_nothing_is_automatic(client, sql, fake_clock):
    as_user(client, "GRD-017")
    send(client, "STU-001", SECRET_TEXT)
    assert sql("SELECT status FROM users WHERE id = 'GRD-017'") == [("active",)]  # not punished automatically

    as_user(client, "TCH-001")
    assert client.get("/admin/safeguarding").status_code == 403
    as_user(client, "ADM-002")
    assert client.get("/admin/safeguarding").json() == []                     # other school's events hidden
    event_id = sql("SELECT id FROM safeguarding_events")[0][0]
    assert client.post(f"/admin/safeguarding/{event_id}/review",
                       json={"outcome": "escalated", "notes": "not my school"}).status_code == 404

    as_user(client, "ADM-001")
    assert len(client.get("/admin/safeguarding").json()) == 1
    r = client.post(f"/admin/safeguarding/{event_id}/review",
                    json={"outcome": "escalated", "notes": "Unknown adult; contacting the family."})
    assert r.status_code == 200 and r.json()["status"] == "escalated"
    assert ("PLT-001", "safeguarding_alert") in sql("SELECT recipient_id, template FROM notifications")
    assert sql("SELECT actor_id, before, after FROM audit_logs WHERE action = 'safeguarding.reviewed'") == \
        [("ADM-001", {"status": "open"}, {"status": "escalated"})]

    as_user(client, "PLT-001")                                                 # escalation reaches the platform admin
    assert [e["status"] for e in client.get("/admin/safeguarding").json()] == ["escalated"]
