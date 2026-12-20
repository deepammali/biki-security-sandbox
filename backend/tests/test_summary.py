"""Feature 17: guardian summary (product context: approved summaries, not raw
private AI conversations)."""

from tests.conftest import as_user


def test_guardian_gets_one_summary_per_verified_child(client, fake_clock):
    as_user(client, "GRD-001")
    r = client.get("/guardian/summary")
    assert r.status_code == 200
    children = r.json()
    assert [c["student"]["id"] for c in children] == ["STU-001", "STU-017"]
    first = children[0]
    assert set(first) == {"student", "reports", "results", "consent"}
    assert first["reports"][0]["mean_score"] == 60.0
    assert len(first["results"]) == 5
    assert first["consent"] == {"tutoring": "granted", "assessment_processing": "granted",
                                "learning_analytics": "granted"}


def test_summary_contains_no_answers_and_no_ai_conversations(client, sql, fake_clock):
    as_user(client, "GRD-001")
    text = client.get("/guardian/summary").text
    assert "answers" not in text and "answer_key" not in text
    sample = sql("SELECT student_message FROM ai_interactions WHERE student_id = 'STU-001' LIMIT 1")[0][0]
    assert sample not in text and "tutor_message" not in text


def test_unverified_claim_does_not_appear(client, fake_clock):
    as_user(client, "GRD-001")
    client.post("/guardian/links", json={"student_id": "STU-002"})
    assert [c["student"]["id"] for c in client.get("/guardian/summary").json()] == ["STU-001", "STU-017"]


def test_summary_is_for_guardians_only(client, fake_clock):
    for user in ("STU-001", "TCH-001", "ADM-001", "PLT-001"):
        as_user(client, user)
        assert client.get("/guardian/summary").status_code == 403
