"""Feature 8 against the database: actor facts come from server-side records,
and denials are recorded and surface as 'not found'."""

from datetime import datetime, timezone

import pytest

from app.core import db as app_db
from app.models import User
from app.services import authz_service
from app.services.policy import Resource

NOW = datetime(2026, 12, 18, 9, 0, tzinfo=timezone.utc)


def actor_for(user_id):
    with app_db.SessionLocal() as db:
        return authz_service.load_actor(db, db.get(User, user_id), NOW)


def test_actor_facts_come_from_the_database(database):
    assert actor_for("STU-001").school_id == "SCH-001"
    assert actor_for("STU-001").class_id == "CLS-001"
    teacher = actor_for("TCH-003")
    assert (teacher.school_id, teacher.class_ids) == ("SCH-001", frozenset({"CLS-001", "CLS-002"}))
    assert actor_for("GRD-001").child_ids == frozenset({"STU-001", "STU-017"})
    assert actor_for("ADM-002").school_id == "SCH-002"


def test_unverified_guardian_link_grants_nothing(database, sql):
    """A claimed but unverified link (1.27) must not count as a child."""
    sql("INSERT INTO guardian_students (guardian_id, student_id, claimed_at) "
        "VALUES ('GRD-001', 'STU-002', now())")
    assert "STU-002" not in actor_for("GRD-001").child_ids


def test_denial_is_recorded_and_looks_like_not_found(database, sql):
    """INC-001: STU-001 asks for STU-011's report."""
    actor = actor_for("STU-001")
    other = Resource("report", "LIR-011", school_id="SCH-002", class_id="CLS-003", student_id="STU-011")
    with app_db.SessionLocal() as db, pytest.raises(authz_service.RecordNotFound):
        authz_service.authorize(db, actor, "view_report", other, NOW)
    rows = sql("SELECT category, event_type, actor_id, target_ref FROM security_events WHERE source = 'live'")
    assert rows == [("authorisation", "access_denied", "STU-001", "view_report:report:LIR-011")]


def test_allowed_request_records_nothing(database, sql):
    actor = actor_for("STU-001")
    own = Resource("report", "LIR-001", school_id="SCH-001", class_id="CLS-001", student_id="STU-001")
    with app_db.SessionLocal() as db:
        authz_service.authorize(db, actor, "view_report", own, NOW)
    assert sql("SELECT count(*) FROM security_events WHERE source = 'live'")[0][0] == 0


def test_role_level_denial_is_forbidden(database, sql):
    with app_db.SessionLocal() as db, pytest.raises(authz_service.Forbidden):
        authz_service.require_role(db, actor_for("STU-001"), "create_teacher_account", NOW)
    assert sql("SELECT event_type FROM security_events WHERE source = 'live'") == [("access_denied",)]
