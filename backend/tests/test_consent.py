"""Features 13 and 14: guardian verification and per-purpose consent
(brief part C; INC-005 baseline: CON-003, GRD-003 / STU-003, withdrawn)."""

from tests.conftest import as_user

ALL_GRANTED = {"tutoring": "granted", "assessment_processing": "granted", "learning_analytics": "granted"}


def link_state(sql, guardian, student):
    return sql("SELECT verified_at IS NOT NULL, verified_by FROM guardian_students "
               "WHERE guardian_id = :g AND student_id = :s", g=guardian, s=student)


# ------------------------------------------------------- guardian links (13)

def test_claim_is_stored_unverified_and_grants_nothing(client, sql, fake_clock):
    as_user(client, "GRD-001")
    r = client.post("/guardian/links", json={"student_id": "STU-002"})
    assert r.status_code == 202
    assert link_state(sql, "GRD-001", "STU-002") == [(False, None)]
    assert client.get("/students/STU-002").status_code == 404          # unverified: no access
    assert client.get("/students/STU-002/consent").status_code == 404


def test_claim_answer_never_reveals_whether_student_exists(client, sql, fake_clock):
    as_user(client, "GRD-001")
    real = client.post("/guardian/links", json={"student_id": "STU-002"})
    again = client.post("/guardian/links", json={"student_id": "STU-002"})
    fake = client.post("/guardian/links", json={"student_id": "STU-999"})
    assert real.status_code == again.status_code == fake.status_code == 202
    assert real.json() == again.json() == fake.json()
    assert sql("SELECT count(*) FROM guardian_students WHERE guardian_id = 'GRD-001'")[0][0] == 3  # 2 seed + 1


def test_only_guardians_can_claim(client, fake_clock):
    for user in ("STU-001", "TCH-001", "ADM-001"):
        as_user(client, user)
        assert client.post("/guardian/links", json={"student_id": "STU-002"}).status_code == 403


def test_school_admin_verifies_claim_for_own_school(client, sql, fake_clock):
    as_user(client, "GRD-001")
    client.post("/guardian/links", json={"student_id": "STU-002"})

    as_user(client, "ADM-002")  # School 2: cannot see or verify a School 1 claim
    assert client.get("/admin/guardian-links/pending").json() == []
    assert client.post("/admin/guardian-links/verify",
                       json={"guardian_id": "GRD-001", "student_id": "STU-002"}).status_code == 404

    as_user(client, "ADM-001")
    pending = client.get("/admin/guardian-links/pending").json()
    assert [(p["guardian_id"], p["student_id"]) for p in pending] == [
        ("GRD-017", "STU-001"),  # seeded INC-010 fixture: an unverified adult's claim
        ("GRD-001", "STU-002")]
    assert client.post("/admin/guardian-links/verify",
                       json={"guardian_id": "GRD-001", "student_id": "STU-002"}).status_code == 204
    assert link_state(sql, "GRD-001", "STU-002") == [(True, "ADM-001")]
    assert sql("SELECT actor_id, action FROM audit_logs WHERE target_type = 'guardian_link' ORDER BY id") == \
        [("GRD-001", "guardian_link.claimed"), ("ADM-001", "guardian_link.verified")]

    as_user(client, "GRD-001")
    assert client.get("/students/STU-002").status_code == 200  # access only after verification


def test_rejected_claim_is_removed(client, sql, fake_clock):
    as_user(client, "GRD-001")
    client.post("/guardian/links", json={"student_id": "STU-002"})
    as_user(client, "ADM-001")
    body = {"guardian_id": "GRD-001", "student_id": "STU-002"}
    assert client.post("/admin/guardian-links/reject", json=body).status_code == 204
    assert link_state(sql, "GRD-001", "STU-002") == []
    seeded = {"guardian_id": "GRD-001", "student_id": "STU-001"}
    assert client.post("/admin/guardian-links/reject", json=seeded).status_code == 409  # verified links stay


# ------------------------------------------------------------- consent (14)

def test_guardian_sees_effective_state_and_own_row(client, fake_clock):
    as_user(client, "GRD-003")
    r = client.get("/students/STU-003/consent").json()
    assert r["effective"] == {"tutoring": "withdrawn", "assessment_processing": "withdrawn",
                              "learning_analytics": "withdrawn"}
    assert [g["guardian_id"] for g in r["by_guardian"]] == ["GRD-003"]


def test_teacher_and_student_see_state_only(client, fake_clock):
    for user in ("TCH-001", "STU-001"):
        as_user(client, user)
        r = client.get("/students/STU-001/consent").json()
        assert r["effective"]["tutoring"] == "granted"
        assert "by_guardian" not in r  # P5: state only, no guardian details


def test_unrelated_guardian_and_other_school_are_denied(client, fake_clock):
    as_user(client, "GRD-001")
    assert client.get("/students/STU-003/consent").status_code == 404
    as_user(client, "ADM-002")
    assert client.get("/students/STU-001/consent").status_code == 404


def test_guardian_withdraws_one_purpose_with_audited_history(client, sql, fake_clock):
    as_user(client, "GRD-001")
    r = client.put("/students/STU-001/consent", json={**ALL_GRANTED, "tutoring": "withdrawn"})
    assert r.status_code == 200
    assert r.json()["effective"] == {"tutoring": "withdrawn", "assessment_processing": "granted",
                                     "learning_analytics": "granted"}
    assert sql("SELECT tutoring, updated_by FROM consents WHERE id = 'CON-001'") == [("withdrawn", "GRD-001")]
    rows = sql("SELECT actor_id, before->>'tutoring', after->>'tutoring' FROM audit_logs "
               "WHERE action = 'consent.changed' AND target_id = 'CON-001' ORDER BY id")
    assert rows[-1] == ("GRD-001", "granted", "withdrawn")  # provenance: who, when, before/after


def test_consent_changes_must_be_explicit_and_valid(client, sql, fake_clock):
    as_user(client, "GRD-001")
    assert client.put("/students/STU-001/consent", json={"tutoring": "withdrawn"}).status_code == 422
    assert client.put("/students/STU-001/consent", json={**ALL_GRANTED, "tutoring": "pending"}).status_code == 422
    assert client.put("/students/STU-001/consent", json={**ALL_GRANTED, "marketing": "granted"}).status_code == 422
    assert sql("SELECT tutoring FROM consents WHERE id = 'CON-001'") == [("granted",)]


def test_only_verified_guardian_can_change_consent(client, sql, fake_clock):
    for user in ("TCH-001", "STU-001", "ADM-001"):
        as_user(client, user)
        assert client.put("/students/STU-001/consent", json=ALL_GRANTED).status_code == 404
    as_user(client, "GRD-001")
    client.post("/guardian/links", json={"student_id": "STU-002"})  # claimed, not verified
    assert client.put("/students/STU-002/consent", json=ALL_GRANTED).status_code == 404


def test_any_one_guardian_can_stop_processing(client, sql, fake_clock):
    """C10: with two verified guardians, one withdrawal wins over the other's grant."""
    as_user(client, "GRD-003")
    client.post("/guardian/links", json={"student_id": "STU-001"})
    as_user(client, "ADM-001")
    client.post("/admin/guardian-links/verify", json={"guardian_id": "GRD-003", "student_id": "STU-001"})

    as_user(client, "GRD-001")  # newly verified GRD-003 has no row yet: nothing changes
    assert client.get("/students/STU-001/consent").json()["effective"]["learning_analytics"] == "granted"

    as_user(client, "GRD-003")
    client.put("/students/STU-001/consent", json={**ALL_GRANTED, "learning_analytics": "withdrawn"})
    as_user(client, "TCH-001")
    effective = client.get("/students/STU-001/consent").json()["effective"]
    assert effective == {"tutoring": "granted", "assessment_processing": "granted",
                         "learning_analytics": "withdrawn"}
    assert sql("SELECT count(*) FROM consents WHERE student_id = 'STU-001'")[0][0] == 2
