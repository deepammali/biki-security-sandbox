"""Features 9–11: scoped record reads over real HTTP (brief part B).

Seed facts used: STU-001..005 in CLS-001 and STU-006..010 in CLS-002
(School 1); STU-011..015 in CLS-003 and STU-016..020 in CLS-004
(School 2). TCH-001 teaches CLS-001, TCH-003 teaches CLS-001 and CLS-002,
TCH-004 teaches CLS-003. GRD-001's verified children: STU-001 (School 1)
and STU-017 (School 2). LIR-0NN is STU-0NN's report.
"""

from app.main import app
from tests.conftest import login

EMAIL = {
    "STU-001": "learner01@example.invalid",
    "TCH-001": "teacher1@example.invalid",
    "TCH-003": "teacher3@example.invalid",
    "TCH-004": "teacher4@example.invalid",
    "GRD-001": "guardian1@example.invalid",
    "ADM-001": "schooladmin1@example.invalid",
    "PLT-001": "platformadmin@example.invalid",
}
NOT_FOUND = {"detail": "not found"}


def as_user(client, user_id):
    assert login(client, EMAIL[user_id]).status_code == 200
    return client


def denials(sql):
    return sql("SELECT actor_id, target_ref FROM security_events WHERE event_type = 'access_denied'")


# ------------------------------------------------------------ incidents

def test_inc001_student_cannot_read_another_students_report(client, sql, fake_clock):
    as_user(client, "STU-001")
    assert client.get("/reports/LIR-001").status_code == 200        # own: allowed
    denied = client.get("/reports/LIR-011")                          # STU-011's: denied
    missing = client.get("/reports/LIR-999")                         # does not exist
    assert denied.status_code == missing.status_code == 404
    assert denied.json() == missing.json() == NOT_FOUND              # indistinguishable
    assert denials(sql) == [("STU-001", "view_report:report:LIR-011")]


def test_inc002_teacher_cannot_read_another_schools_student(client, sql, fake_clock):
    as_user(client, "TCH-001")
    assert client.get("/students/STU-001").status_code == 200       # comparison case: own class
    r = client.get("/students/STU-011")                              # School 2
    assert (r.status_code, r.json()) == (404, NOT_FOUND)
    assert denials(sql) == [("TCH-001", "view_student_profile:student:STU-011")]


# ------------------------------------------------------- scope per role

def test_teacher_only_sees_assigned_classes(client, fake_clock):
    as_user(client, "TCH-001")
    assert client.get("/students/STU-006").status_code == 404       # same school, other class
    ids = [s["id"] for s in client.get("/students").json()]
    assert ids == ["STU-001", "STU-002", "STU-003", "STU-004", "STU-005"]


def test_teacher_with_two_classes_sees_both(client, fake_clock):
    as_user(client, "TCH-003")
    assert client.get("/students/STU-006").status_code == 200
    assert len(client.get("/students").json()) == 10


def test_guardian_sees_verified_children_only(client, fake_clock):
    as_user(client, "GRD-001")
    assert [s["id"] for s in client.get("/students").json()] == ["STU-001", "STU-017"]
    assert client.get("/students/STU-017/results").status_code == 200  # child in School 2
    assert client.get("/students/STU-002").status_code == 404           # unrelated child
    assert client.get("/reports/LIR-002").status_code == 404


def test_school_admin_limited_to_own_school(client, fake_clock):
    as_user(client, "ADM-001")
    assert len(client.get("/students").json()) == 10
    assert client.get("/students/STU-006/results").status_code == 200
    assert client.get("/students/STU-011").status_code == 404


def test_platform_admin_has_no_routine_child_access(client, fake_clock):
    as_user(client, "PLT-001")
    assert client.get("/students").json() == []
    assert client.get("/students/STU-001").status_code == 404
    assert client.get("/reports/LIR-001").status_code == 404


def test_student_sees_only_self(client, fake_clock):
    as_user(client, "STU-001")
    assert [s["id"] for s in client.get("/students").json()] == ["STU-001"]
    assert client.get("/students/STU-002/results").status_code == 404


# --------------------------------------------------- fields per role (10)

def test_ordinary_responses_carry_no_unnecessary_personal_fields(client, fake_clock):
    as_user(client, "TCH-001")
    student = client.get("/students/STU-001").json()
    assert set(student) == {"id", "display_name", "school_id", "class_id"}  # no email, no age band


def test_results_have_scores_but_no_answers(client, fake_clock):
    as_user(client, "STU-001")
    results = client.get("/students/STU-001/results").json()
    assert [(r["id"], r["official_score"]) for r in results][:1] == [("SUB-001", 40)]
    assert len(results) == 5
    assert all("answers" not in r for r in results)


def test_submission_detail_shows_answers_never_answer_keys(client, fake_clock):
    as_user(client, "STU-001")
    r = client.get("/submissions/SUB-001")
    assert r.status_code == 200
    assert r.json()["answers"]["ASM-001-Q1"] == "B"
    assert "answer_key" not in r.text


def test_guardian_gets_scores_but_not_raw_answers(client, fake_clock):
    """P2: guardians see results, not the answers themselves."""
    as_user(client, "GRD-001")
    assert client.get("/students/STU-001/results").status_code == 200
    assert client.get("/submissions/SUB-001").status_code == 404


# ------------------------------------------- client-supplied fields (11)

def test_client_supplied_tenant_and_role_fields_change_nothing(client, fake_clock):
    as_user(client, "TCH-001")
    r = client.get("/students/STU-011", params={"school_id": "SCH-002", "role": "school_admin"},
                   headers={"X-Role": "platform_admin", "X-School-Id": "SCH-002"})
    assert r.status_code == 404


def test_malformed_ids_are_rejected(client, fake_clock):
    as_user(client, "STU-001")
    assert client.get("/students/STU-001' OR '1'='1").status_code == 422
    assert client.get("/reports/../users").status_code in (404, 422)


def test_every_request_body_model_rejects_unknown_fields():
    """Feature 11 guard, read from the public OpenAPI description: every JSON
    request body must forbid extra fields (additionalProperties: false)."""
    spec = app.openapi()
    checked = []
    for path, methods in spec["paths"].items():
        for operation in methods.values():
            body = operation.get("requestBody", {}).get("content", {}).get("application/json")
            if body:
                name = body["schema"]["$ref"].rsplit("/", 1)[-1]
                schema = spec["components"]["schemas"][name]
                assert schema.get("additionalProperties") is False, f"{path} accepts unknown fields"
                checked.append(path)
    assert "/auth/login" in checked  # the guard really inspected a body


# -------------------------------------------------- transfer (1.7, C13)

def test_after_transfer_old_marks_stay_with_the_issuing_school(client, sql, fake_clock):
    sql("UPDATE students SET class_id = 'CLS-003', school_id = 'SCH-002' WHERE user_id = 'STU-001'")
    as_user(client, "TCH-004")                                   # new teacher, School 2
    assert client.get("/students/STU-001").status_code == 200
    assert client.get("/students/STU-001/results").json() == []  # School 1 marks hidden
    assert client.get("/submissions/SUB-001").status_code == 404

    as_user(client, "TCH-001")                                   # old teacher, School 1
    assert client.get("/students/STU-001").status_code == 404    # no longer in their class
    assert client.get("/submissions/SUB-001").status_code == 200  # but the marks they issued remain
