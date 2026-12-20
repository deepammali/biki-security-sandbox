"""Feature 25: report recompute worker (brief D: reports stay consistent with
source results; DESIGN_DECISIONS 1.23)."""

from datetime import datetime, timezone

from app.core import db as app_db
from app.services import job_service, report_service
from tests.conftest import as_user

LATER = datetime(2026, 12, 18, 9, 5, tzinfo=timezone.utc)
ALL_GRANTED = {"tutoring": "granted", "assessment_processing": "granted", "learning_analytics": "granted"}


def run_worker(now=LATER):
    with app_db.SessionLocal() as db:
        job = job_service.run_once(db, now)
        return None if job is None else (job.kind, job.status, job.last_error)


def report(sql, report_id="LIR-001"):
    return sql("SELECT mean_score, version, is_stale FROM learning_reports WHERE id = :r", r=report_id)[0]


def correct_sub001(client, score=60):
    as_user(client, "TCH-001")
    assert client.post("/submissions/SUB-001/corrections",
                       json={"official_score": score, "reason": "Q3 key was ambiguous",
                             "expected_version": 1}).status_code == 200


def test_correction_then_worker_brings_report_back_in_line(client, sql, fake_clock):
    assert report(sql) == (60.0, 1, False)           # baseline: mean of 40, 80, 80, 60, 40
    correct_sub001(client)                            # SUB-001: 40 -> 60
    assert report(sql)[2] is True                     # stale right away, same transaction
    assert run_worker() == ("recompute_report", "done", None)
    assert report(sql) == (64.0, 2, False)            # (60+80+80+60+40)/5
    assert run_worker() is None                       # nothing left to do


def test_report_shows_stale_state_until_recomputed(client, fake_clock):
    correct_sub001(client)
    as_user(client, "STU-001")
    r = client.get("/reports/LIR-001").json()
    assert (r["is_stale"], r["mean_score"]) == (True, 60.0)  # old number, clearly marked stale
    run_worker()
    assert client.get("/reports/LIR-001").json()["is_stale"] is False


def test_withdrawal_cancels_the_queued_recompute_immediately(client, sql, fake_clock):
    """INC-005 (queued work): the withdrawal itself cancels the pending job."""
    correct_sub001(client)
    as_user(client, "GRD-001")
    client.put("/students/STU-001/consent", json={**ALL_GRANTED, "learning_analytics": "withdrawn"})
    assert sql("SELECT status FROM jobs WHERE kind = 'recompute_report'") == [("cancelled",)]
    assert run_worker() is None                      # nothing due (deletion is 90 days away)
    assert report(sql) == (60.0, 1, True)            # not recomputed; stays visibly stale


def test_worker_rechecks_consent_when_the_job_runs(client, sql, fake_clock):
    """Second line of defence: if consent changes by any route after queueing,
    the job is still refused at run time."""
    correct_sub001(client)
    sql("UPDATE consents SET learning_analytics = 'withdrawn' WHERE id = 'CON-001'")
    assert run_worker() == ("recompute_report", "cancelled", None)
    assert report(sql) == (60.0, 1, True)


def test_two_workers_never_take_the_same_job(client, sql, fake_clock):
    correct_sub001(client)
    as_user(client, "TCH-001")  # SUB-006 is STU-002's: a second student, so a second job
    assert client.post("/submissions/SUB-006/corrections",
                       json={"official_score": 60, "reason": "re-marked question 2",
                             "expected_version": 1}).status_code == 200
    assert sql("SELECT count(*) FROM jobs WHERE status = 'pending'")[0][0] == 2
    with app_db.SessionLocal() as a, app_db.SessionLocal() as b:
        from app.repositories import jobs as job_repo
        first = job_repo.claim_next_due(a, LATER)
        second = job_repo.claim_next_due(b, LATER)   # SKIP LOCKED: the other job, not the same one
        assert first is not None and second is not None and first.id != second.id
        a.rollback()
        b.rollback()


def test_failed_job_is_recorded_and_changes_nothing(client, sql, fake_clock, monkeypatch):
    correct_sub001(client)

    def boom(*args, **kwargs):
        raise RuntimeError("simulated crash")
    monkeypatch.setattr(report_service, "recompute", boom)
    assert run_worker() == ("recompute_report", "failed", "RuntimeError")
    assert report(sql) == (60.0, 1, True)


def test_repeated_changes_queue_one_job_per_student_and_year(client, sql, fake_clock):
    correct_sub001(client)
    as_user(client, "TCH-001")
    client.post("/submissions/SUB-002/corrections",
                json={"official_score": 60, "reason": "re-marked question 2", "expected_version": 1})
    assert sql("SELECT count(*) FROM jobs WHERE status = 'pending'")[0][0] == 1


def test_future_jobs_wait_until_due(client, sql, fake_clock):
    correct_sub001(client)
    sql("UPDATE jobs SET run_after = '2027-01-01T00:00:00Z'")
    assert run_worker() is None


def test_enqueue_keeps_working_once_the_statement_is_prepared(database, fake_clock):
    """Regression: psycopg prepares a statement after 5 uses on a connection;
    the duplicate-job guard must still find its partial index."""
    from app.core import db as app_db
    from app.repositories import jobs as job_repo
    with app_db.SessionLocal() as db:
        for n in range(1, 13):  # 12 students, one connection
            job_repo.enqueue(db, f"STU-{n:03d}", "recompute_report", "learning_analytics", "2026-27",
                             fake_clock.now(), fake_clock.now())
        job_repo.enqueue(db, "STU-001", "recompute_report", "learning_analytics", "2026-27",
                         fake_clock.now(), fake_clock.now())  # duplicate: ignored
        db.commit()
    from sqlalchemy import text
    with app_db.engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM jobs")).scalar() == 12
