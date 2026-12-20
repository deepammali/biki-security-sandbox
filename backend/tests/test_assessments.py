"""Feature 22: assessment view (brief part D; DESIGN_DECISIONS 1.18)."""

from tests.conftest import as_user


def test_student_sees_own_class_assessments_without_keys(client, fake_clock):
    as_user(client, "STU-001")
    assert [a["id"] for a in client.get("/assessments").json()] == ["ASM-001", "ASM-002", "ASM-003"]
    r = client.get("/assessments/ASM-001")
    assert r.status_code == 200
    items = r.json()["items"]
    assert [(i["id"], i["points"]) for i in items][:1] == [("ASM-001-Q1", 20)]
    assert all(set(i) == {"id", "position", "prompt", "points"} for i in items)
    assert "answer_key" not in r.text


def test_student_cannot_open_other_class_assessment_or_keys(client, fake_clock):
    as_user(client, "STU-001")
    assert client.get("/assessments/ASM-004").status_code == 404  # CLS-002
    assert client.get("/assessments/ASM-001/answer-keys").status_code == 404


def test_teacher_of_class_reads_answer_keys(client, fake_clock):
    as_user(client, "TCH-001")
    keys = client.get("/assessments/ASM-001/answer-keys").json()
    assert keys == {"ASM-001-Q1": "B", "ASM-001-Q2": "B", "ASM-001-Q3": "C",
                    "ASM-001-Q4": "C", "ASM-001-Q5": "B"}
    assert client.get("/assessments/ASM-004/answer-keys").status_code == 404  # not their class


def test_school_admin_sees_assessments_but_not_keys(client, fake_clock):
    """P1: least privilege — keys are for teaching and marking only."""
    as_user(client, "ADM-001")
    assert len(client.get("/assessments").json()) == 6
    assert client.get("/assessments/ASM-001").status_code == 200
    assert client.get("/assessments/ASM-001/answer-keys").status_code == 404
    assert client.get("/assessments/ASM-007").status_code == 404  # School 2


def test_guardian_and_platform_admin_have_no_assessment_access(client, fake_clock):
    for user in ("GRD-001", "PLT-001"):
        as_user(client, user)
        assert client.get("/assessments").json() == []
        assert client.get("/assessments/ASM-001").status_code == 404
