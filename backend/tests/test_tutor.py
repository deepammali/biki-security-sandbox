"""Feature 35 (and 15 for tutoring): mock AI tutor with consent and rate limit
(brief F: excess tutor requests; product context: consent for tutoring)."""

from tests.conftest import as_user, login, make_client

ASK = {"message": "Why do objects accelerate?", "mode": "learn"}


def test_student_gets_a_mock_reply_that_is_stored(client, sql, fake_clock):
    as_user(client, "STU-001")
    r = client.post("/tutor", json=ASK)
    assert r.status_code == 201
    body = r.json()
    assert body["tutor_message"].startswith("Mock tutor:") and body["id"] == "AI-151"
    assert sql("SELECT student_id, school_id, mode FROM ai_interactions WHERE id = 'AI-151'") == \
        [("STU-001", "SCH-001", "learn")]


def test_no_tutoring_without_consent(client, sql, fake_clock):
    """STU-003's consent is withdrawn: refused, nothing stored."""
    before = sql("SELECT count(*) FROM ai_interactions WHERE student_id = 'STU-003'")[0][0]
    with make_client() as learner:
        login(learner, "learner03@example.invalid")
        r = learner.post("/tutor", json=ASK)
    assert (r.status_code, r.json()["detail"]) == (403, "guardian consent required for tutoring")
    assert sql("SELECT count(*) FROM ai_interactions WHERE student_id = 'STU-003'")[0][0] == before


def test_withdrawal_stops_tutoring_in_an_active_session(client, sql, fake_clock):
    with make_client() as learner:
        as_user(learner, "STU-001")
        assert learner.post("/tutor", json=ASK).status_code == 201
        as_user(client, "GRD-001")
        client.put("/students/STU-001/consent", json={"tutoring": "withdrawn", "assessment_processing": "granted",
                                                      "learning_analytics": "granted"})
        assert learner.post("/tutor", json=ASK).status_code == 403


def test_excess_tutor_requests_are_limited(client, sql, fake_clock):
    as_user(client, "STU-001")
    codes = [client.post("/tutor", json=ASK).status_code for _ in range(7)]
    assert codes == [201] * 5 + [429] * 2
    assert sql("SELECT count(*) FROM security_events WHERE event_type = 'tutor_rate_limited'")[0][0] == 2
    fake_clock.advance(minutes=2)
    assert client.post("/tutor", json=ASK).status_code == 201


def test_only_students_use_the_tutor(client, fake_clock):
    for user in ("TCH-001", "GRD-001", "ADM-001", "PLT-001"):
        as_user(client, user)
        assert client.post("/tutor", json=ASK).status_code == 403


def test_tutor_input_is_validated(client, fake_clock):
    as_user(client, "STU-001")
    assert client.post("/tutor", json={**ASK, "message": "x" * 1001}).status_code == 422
    assert client.post("/tutor", json={**ASK, "mode": "jailbreak"}).status_code == 422
    assert client.post("/tutor", json={**ASK, "student_id": "STU-002"}).status_code == 422


def test_conversations_are_private_to_the_student(client, fake_clock):
    as_user(client, "STU-001")
    assert len(client.get("/students/STU-001/ai-interactions").json()) > 0
    assert client.get("/students/STU-002/ai-interactions").status_code == 404
    for user in ("GRD-001", "TCH-001", "ADM-001"):
        as_user(client, user)
        assert client.get("/students/STU-001/ai-interactions").status_code == 404
