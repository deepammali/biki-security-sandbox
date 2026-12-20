"""Feature 16 / INC-005: a guardian withdraws consent while the learner has an
active session and a queued task. Replayed on a test copy: CON-003 is first
set back to granted, then GRD-003 withdraws it (brief part C)."""

from datetime import timedelta

from app.core import db as app_db
from app.services import job_service
from tests.conftest import as_user, login, make_client

ALL = ("tutoring", "assessment_processing", "learning_analytics")
GRANTED = {p: "granted" for p in ALL}
WITHDRAWN = {p: "withdrawn" for p in ALL}


def run_jobs(now):
    done = []
    while True:
        with app_db.SessionLocal() as db:
            job = job_service.run_once(db, now)
            if job is None:
                return done
            done.append((job.kind, job.purpose, job.status))


def jobs(sql):
    return sql("SELECT kind, purpose, status FROM jobs WHERE student_id = 'STU-003' ORDER BY id")


def setup_incident(client, sql):
    sql("UPDATE consents SET tutoring = 'granted', assessment_processing = 'granted', "
        "learning_analytics = 'granted' WHERE id = 'CON-003'")
    as_user(client, "TCH-001")  # queued task: a correction queues STU-003's report recompute
    assert client.post("/submissions/SUB-011/corrections",
                       json={"official_score": 100, "reason": "full marks after review",
                             "expected_version": 1}).status_code == 200
    assert jobs(sql) == [("recompute_report", "learning_analytics", "pending")]


def test_inc005_withdrawal_stops_queued_work_and_the_active_session(client, sql, fake_clock):
    setup_incident(client, sql)
    with make_client() as learner:
        assert login(learner, "learner03@example.invalid").status_code == 200  # active session

        as_user(client, "GRD-003")
        assert client.put("/students/STU-003/consent", json=WITHDRAWN).status_code == 200

        # queued work: cancelled in the same transaction as the withdrawal
        assert ("recompute_report", "learning_analytics", "cancelled") in jobs(sql)
        # existing session: still signed in, but new restricted processing is refused
        assert learner.get("/auth/me").status_code == 200
        r = learner.post("/assessments/ASM-003/submissions",
                         json={"logical_request_id": "REQ-INC005", "answers": {"ASM-003-Q1": "A"}})
        assert r.status_code == 403
    assert sql("SELECT count(*) FROM submissions WHERE student_id = 'STU-003'")[0][0] == 5


def test_withdrawal_schedules_notice_then_deletion_90_days_later(client, sql, fake_clock):
    setup_incident(client, sql)
    as_user(client, "GRD-003")
    client.put("/students/STU-003/consent", json=WITHDRAWN)
    scheduled = sql("SELECT kind, purpose FROM jobs "
                    "WHERE student_id = 'STU-003' AND status = 'pending' ORDER BY kind, purpose")
    assert scheduled == [
        ("delete_purpose_data", "learning_analytics"), ("delete_purpose_data", "tutoring"),
        ("deletion_notice", "learning_analytics"), ("deletion_notice", "tutoring")]
    # no automatic deletion of assessment data: official scores are the school's record

    start = fake_clock.now()
    assert run_jobs(start + timedelta(days=1)) == []                        # nothing due yet
    notices = run_jobs(start + timedelta(days=88, minutes=1))               # 48 h before deletion
    assert sorted(notices) == [("deletion_notice", "learning_analytics", "done"),
                               ("deletion_notice", "tutoring", "done")]
    assert sql("SELECT DISTINCT recipient_id, template FROM notifications") == [("GRD-003", "deletion_notice")]

    ai_before = sql("SELECT count(*) FROM ai_interactions WHERE student_id = 'STU-003'")[0][0]
    assert ai_before > 0
    run_jobs(start + timedelta(days=90, minutes=1))
    assert sql("SELECT count(*) FROM ai_interactions WHERE student_id = 'STU-003'")[0][0] == 0
    assert sql("SELECT count(*) FROM learning_reports WHERE student_id = 'STU-003'")[0][0] == 0
    assert sql("SELECT count(*) FROM submissions WHERE student_id = 'STU-003'")[0][0] == 5  # kept
    proof = sql("SELECT actor_id, after->>'deleted', (after->>'rows')::int FROM audit_logs "
                "WHERE action = 'purpose_data.deleted' ORDER BY id")
    assert proof == [(None, "ai_interactions", ai_before), (None, "learning_reports", 1)]


def test_granting_again_cancels_deletion_and_requeues_the_report(client, sql, fake_clock):
    setup_incident(client, sql)
    as_user(client, "GRD-003")
    client.put("/students/STU-003/consent", json=WITHDRAWN)
    client.put("/students/STU-003/consent", json=GRANTED)
    pending = sql("SELECT kind FROM jobs WHERE student_id = 'STU-003' AND status = 'pending'")
    assert pending == [("recompute_report",)]  # deletion and notice jobs cancelled
    assert run_jobs(fake_clock.now()) == [("recompute_report", "learning_analytics", "done")]
    assert sql("SELECT is_stale FROM learning_reports WHERE student_id = 'STU-003'") == [(False,)]


def test_withdrawing_assessment_processing_alone_deletes_nothing(client, sql, fake_clock):
    sql("UPDATE consents SET tutoring = 'granted', assessment_processing = 'granted', "
        "learning_analytics = 'granted' WHERE id = 'CON-003'")
    as_user(client, "GRD-003")
    client.put("/students/STU-003/consent", json={**GRANTED, "assessment_processing": "withdrawn"})
    assert sql("SELECT count(*) FROM jobs WHERE student_id = 'STU-003'")[0][0] == 0
