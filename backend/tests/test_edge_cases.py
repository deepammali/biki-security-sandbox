"""Edge cases found in review (DESIGN_DECISIONS 3.17). Each test was written
to fail before its fix."""

import threading
import time
from datetime import datetime, timedelta, timezone

import pytest

from app.api import limits
from app.core import db as app_db
from app.core.academic import academic_year
from app.models import Student, Teacher, User
from app.services import account_service, report_service
from tests.conftest import as_user, login

STUDENT = "learner01@example.invalid"


# 1. Decision 1.13b: profiles are created only through one guarded function.
def test_profile_must_match_the_users_role(database):
    with app_db.SessionLocal() as db:
        teacher = db.get(User, "TCH-001")
        with pytest.raises(account_service.ProfileRoleMismatch):
            account_service.add_profile(db, teacher, Student(user_id="TCH-001", school_id="SCH-001",
                                                             class_id="CLS-001", display_name="x",
                                                             age_band="13–15"))
        student = db.get(User, "STU-001")
        with pytest.raises(account_service.ProfileRoleMismatch):
            account_service.add_profile(db, student, Teacher(user_id="STU-001", school_id="SCH-001",
                                                             display_name="x"))


# 2. A successful login starts the failure count again.
def test_successful_login_resets_the_failure_count(client, fake_clock):
    for _ in range(4):
        assert login(client, STUDENT, "typo").status_code == 401
    assert login(client, STUDENT).status_code == 200
    assert login(client, STUDENT, "typo").status_code == 401
    assert login(client, STUDENT).status_code == 200  # was 429 before the fix


# 3. The academic year boundary is 1 April in India (IST, UTC+05:30), not UTC.
def test_academic_year_uses_indian_time():
    just_after_midnight_ist = datetime(2027, 3, 31, 19, 0, tzinfo=timezone.utc)  # 1 April 00:30 IST
    assert academic_year(just_after_midnight_ist) == "2027-28"
    just_before_midnight_ist = datetime(2027, 3, 31, 18, 0, tzinfo=timezone.utc)  # 31 March 23:30 IST
    assert academic_year(just_before_midnight_ist) == "2026-27"


# 4. A correction during a recompute must leave the report stale, not "fresh" with old numbers.
def test_correction_during_recompute_is_not_lost(client, sql, fake_clock):
    sql("UPDATE learning_reports SET is_stale = true WHERE id = 'LIR-001'")  # why the job is running
    as_user(client, "TCH-001")
    worker = app_db.SessionLocal()
    report_service.recompute(worker, "STU-001", "2026-27", fake_clock.now())  # worker mid-job (old scores)

    def correct():
        client.post("/submissions/SUB-001/corrections",
                    json={"official_score": 100, "reason": "regraded during recompute", "expected_version": 1})
    t = threading.Thread(target=correct)
    t.start()
    time.sleep(0.5)        # the correction runs (or waits) while the worker's transaction is open
    worker.commit()        # worker saves its report
    worker.close()
    t.join(timeout=10)
    assert sql("SELECT official_score FROM submissions WHERE id = 'SUB-001'") == [(100,)]
    assert sql("SELECT is_stale FROM learning_reports WHERE id = 'LIR-001'") == [(True,)]  # still needs recompute


# 5. The rate limiter forgets clients that have gone quiet.
def test_rate_limiter_forgets_idle_clients(client, monkeypatch, fake_clock):
    monkeypatch.setattr(limits, "SWEEP_EVERY", 1)
    client.get("/auth/me")
    assert "203.0.113.10" in limits.HITS
    fake_clock.advance(minutes=2)
    with __import__("tests.conftest", fromlist=["make_client"]).make_client("203.0.113.99") as other:
        other.get("/auth/me")
    assert "203.0.113.10" not in limits.HITS  # swept: no request within the window


# 6. A retry key belongs to one assessment.
def test_retry_key_reused_on_another_assessment_is_a_conflict(client, sql, fake_clock):
    as_user(client, "STU-001")
    r = client.post("/assessments/ASM-003/submissions",
                    json={"logical_request_id": "REQ-SUB-001", "answers": {"ASM-003-Q1": "A"}})
    assert r.status_code == 409
    assert sql("SELECT count(*) FROM submissions WHERE student_id = 'STU-001'")[0][0] == 5
