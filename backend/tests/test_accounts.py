"""Features 4 and 5: restricted provisioning and account disable (brief part A)."""

from tests.conftest import as_user, login, make_client

NEW_STUDENT = {"email": "newlearner@example.invalid", "display_name": "New Learner",
               "class_id": "CLS-001", "age_band": "13–15"}


def audit(sql, action):
    return sql("SELECT actor_id, target_id, school_id, reason FROM audit_logs WHERE action = :a", a=action)


# ---------------------------------------------------------- provisioning

def test_school_admin_creates_student_in_own_school(client, sql, fake_clock):
    as_user(client, "ADM-001")
    r = client.post("/admin/students", json=NEW_STUDENT)
    assert r.status_code == 201
    body = r.json()
    assert (body["id"], body["role"]) == ("STU-021", "student")  # next id after the seed's STU-020

    assert sql("SELECT role, status FROM users WHERE id = 'STU-021'") == [("student", "active")]
    assert sql("SELECT school_id, class_id FROM students WHERE user_id = 'STU-021'") == [("SCH-001", "CLS-001")]
    assert audit(sql, "user.created") == [("ADM-001", "STU-021", "SCH-001", None)]
    stored = sql("SELECT password_hash FROM users WHERE id = 'STU-021'")[0][0]
    assert body["temporary_password"] not in stored and stored.startswith("$argon2id$")

    with make_client() as new_browser:  # the new student can sign in with the temporary password
        assert login(new_browser, NEW_STUDENT["email"], body["temporary_password"]).status_code == 200


def test_admin_cannot_place_student_in_another_school(client, sql, fake_clock):
    as_user(client, "ADM-001")
    r = client.post("/admin/students", json={**NEW_STUDENT, "class_id": "CLS-003"})  # School 2 class
    assert r.status_code == 404
    assert sql("SELECT count(*) FROM users WHERE email = 'newlearner@example.invalid'")[0][0] == 0


def test_client_cannot_choose_school_or_role(client, sql, fake_clock):
    as_user(client, "ADM-001")
    for extra in ({"school_id": "SCH-002"}, {"role": "teacher"}):
        assert client.post("/admin/students", json={**NEW_STUDENT, **extra}).status_code == 422
    assert sql("SELECT count(*) FROM users")[0][0] == 45


def test_non_admins_cannot_provision(client, sql, fake_clock):
    for user in ("STU-001", "TCH-001", "GRD-001"):
        as_user(client, user)
        assert client.post("/admin/students", json=NEW_STUDENT).status_code == 403
        assert client.post("/admin/teachers", json={"email": "t@example.invalid",
                                                    "display_name": "T"}).status_code == 403
    assert sql("SELECT count(*) FROM users")[0][0] == 45


def test_student_cannot_make_themselves_a_teacher(client, sql, fake_clock):
    """Brief A: a student cannot obtain teacher permissions."""
    as_user(client, "STU-001")
    assert client.post("/admin/teachers/TCH-001/classes", json={"class_id": "CLS-001"}).status_code == 403
    assert client.post("/admin/school-admins", json={"email": "me@example.invalid",
                                                     "school_id": "SCH-001"}).status_code == 403
    assert sql("SELECT role FROM users WHERE id = 'STU-001'") == [("student",)]


def test_duplicate_email_is_refused(client, fake_clock):
    as_user(client, "ADM-001")
    assert client.post("/admin/students", json={**NEW_STUDENT, "email": "LEARNER01@example.invalid"}) \
        .status_code == 409


def test_only_synthetic_addresses_accepted(client, fake_clock):
    as_user(client, "ADM-001")
    assert client.post("/admin/students", json={**NEW_STUDENT, "email": "kid@gmail.com"}).status_code == 422


def test_teacher_creation_and_class_assignment_stay_in_school(client, sql, fake_clock):
    as_user(client, "ADM-001")
    teacher = client.post("/admin/teachers", json={"email": "newteacher@example.invalid",
                                                   "display_name": "New Teacher"}).json()
    assert teacher["id"] == "TCH-007"
    assert sql("SELECT school_id FROM teachers WHERE user_id = 'TCH-007'") == [("SCH-001",)]

    assert client.post("/admin/teachers/TCH-007/classes", json={"class_id": "CLS-002"}).status_code == 204
    assert client.post("/admin/teachers/TCH-007/classes", json={"class_id": "CLS-002"}).status_code == 204  # repeat: no-op
    assert client.post("/admin/teachers/TCH-007/classes", json={"class_id": "CLS-003"}).status_code == 404  # School 2
    assert client.post("/admin/teachers/TCH-004/classes", json={"class_id": "CLS-001"}).status_code == 404  # School 2 teacher
    assert sql("SELECT class_id FROM teacher_classes WHERE teacher_id = 'TCH-007'") == [("CLS-002",)]


def test_only_platform_admin_creates_school_admins(client, sql, fake_clock):
    as_user(client, "ADM-001")
    body = {"email": "admin3@example.invalid", "school_id": "SCH-001"}
    assert client.post("/admin/school-admins", json=body).status_code == 403
    as_user(client, "PLT-001")
    r = client.post("/admin/school-admins", json=body)
    assert (r.status_code, r.json()["id"]) == (201, "ADM-003")
    assert client.post("/admin/school-admins", json={**body, "email": "x@example.invalid",
                                                     "school_id": "SCH-999"}).status_code == 404


# ---------------------------------------------------------------- disable

def test_disabling_blocks_login_and_ends_live_sessions(client, sql, fake_clock):
    with make_client() as student_device:
        as_user(student_device, "STU-002")
        as_user(client, "ADM-001")
        r = client.post("/admin/users/STU-002/disable", json={"reason": "left the school"})
        assert r.status_code == 204
        assert student_device.get("/auth/me").status_code == 401          # live session ended
        assert login(student_device, "learner02@example.invalid").status_code == 401  # cannot sign in
    assert sql("SELECT status FROM users WHERE id = 'STU-002'") == [("disabled",)]
    assert sql("SELECT count(*) FROM sessions WHERE user_id = 'STU-002' AND revoked_at IS NULL")[0][0] == 0
    assert audit(sql, "user.disabled") == [("ADM-001", "STU-002", "SCH-001", "left the school")]


def test_disable_needs_a_reason(client, fake_clock):
    as_user(client, "ADM-001")
    assert client.post("/admin/users/STU-002/disable", json={}).status_code == 422


def test_school_admin_disable_limits(client, sql, fake_clock):
    as_user(client, "ADM-001")
    reason = {"reason": "test reason"}
    assert client.post("/admin/users/STU-011/disable", json=reason).status_code == 404  # other school
    assert client.post("/admin/users/GRD-001/disable", json=reason).status_code == 404  # guardians have no school
    assert client.post("/admin/users/ADM-001/disable", json=reason).status_code == 403  # never yourself
    assert sql("SELECT count(*) FROM users WHERE status = 'disabled'")[0][0] == 0


def test_platform_admin_can_disable_admins_but_not_self(client, sql, fake_clock):
    as_user(client, "PLT-001")
    reason = {"reason": "incident containment"}
    assert client.post("/admin/users/ADM-002/disable", json=reason).status_code == 204
    assert client.post("/admin/users/PLT-001/disable", json=reason).status_code == 403
    assert sql("SELECT id FROM users WHERE status = 'disabled'") == [("ADM-002",)]


# ------------------------------------------------- role change (3.9)

TO_ADMIN = {"role": "school_admin", "reason": "promoted to school admin"}


def test_platform_admin_promotes_teacher_to_school_admin(client, sql, fake_clock):
    with make_client() as teacher_device:
        as_user(teacher_device, "TCH-001")
        as_user(client, "PLT-001")
        assert client.post("/admin/users/TCH-001/role", json=TO_ADMIN).status_code == 204
        assert teacher_device.get("/auth/me").status_code == 401  # old privileges' session ended

        assert sql("SELECT role FROM users WHERE id = 'TCH-001'") == [("school_admin",)]
        assert sql("SELECT school_id FROM school_admins WHERE user_id = 'TCH-001'") == [("SCH-001",)]
        assert sql("SELECT count(*) FROM teachers WHERE user_id = 'TCH-001'")[0][0] == 0
        assert sql("SELECT count(*) FROM teacher_classes WHERE teacher_id = 'TCH-001'")[0][0] == 0
        rows = sql("SELECT actor_id, reason, before, after FROM audit_logs WHERE action = 'user.role_changed'")
        assert rows == [("PLT-001", "promoted to school admin", {"role": "teacher"}, {"role": "school_admin"})]

        as_user(teacher_device, "TCH-001")  # signs in again with the new role and school scope
        assert teacher_device.get("/auth/me").json()["role"] == "school_admin"
        assert len(teacher_device.get("/students").json()) == 10


def test_school_admin_back_to_teacher_needs_a_name(client, sql, fake_clock):
    as_user(client, "PLT-001")
    assert client.post("/admin/users/ADM-001/role",
                       json={"role": "teacher", "reason": "back to teaching"}).status_code == 422
    assert client.post("/admin/users/ADM-001/role",
                       json={"role": "teacher", "reason": "back to teaching",
                             "display_name": "Demo Admin 1"}).status_code == 204
    assert sql("SELECT school_id, display_name FROM teachers WHERE user_id = 'ADM-001'") == \
        [("SCH-001", "Demo Admin 1")]


def test_children_and_guardians_never_change_role(client, sql, fake_clock):
    as_user(client, "PLT-001")
    assert client.post("/admin/users/STU-001/role", json=TO_ADMIN).status_code == 403
    assert client.post("/admin/users/GRD-001/role", json=TO_ADMIN).status_code == 403
    assert client.post("/admin/users/TCH-001/role",
                       json={"role": "student", "reason": "not allowed"}).status_code == 422
    assert sql("SELECT role FROM users WHERE id IN ('STU-001', 'GRD-001') ORDER BY id") == \
        [("guardian",), ("student",)]


def test_only_platform_admin_changes_roles_and_never_own(client, sql, fake_clock):
    as_user(client, "ADM-001")
    assert client.post("/admin/users/TCH-001/role", json=TO_ADMIN).status_code == 403
    as_user(client, "TCH-001")
    assert client.post("/admin/users/TCH-001/role", json=TO_ADMIN).status_code == 403  # self-promotion
    as_user(client, "PLT-001")
    assert client.post("/admin/users/PLT-001/role", json=TO_ADMIN).status_code == 403
    assert sql("SELECT role FROM users WHERE id = 'TCH-001'") == [("teacher",)]


def test_teacher_who_owns_lessons_cannot_be_moved(client, sql, fake_clock):
    sql("INSERT INTO lessons (id, school_id, class_id, author_id, title, body, created_at) "
        "VALUES ('LSN-001', 'SCH-001', 'CLS-001', 'TCH-001', 'Forces', 'Text', now())")
    as_user(client, "PLT-001")
    assert client.post("/admin/users/TCH-001/role", json=TO_ADMIN).status_code == 409
    assert sql("SELECT role FROM users WHERE id = 'TCH-001'") == [("teacher",)]
