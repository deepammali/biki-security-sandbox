"""Running queued jobs (feature 25; DESIGN_DECISIONS 1.23).

One job at a time: claim the oldest due pending job (locked with SKIP
LOCKED, so several workers never take the same one), re-check consent for
the job's purpose right before doing anything, then run it. The job's
status change and its effect commit together.
"""

from datetime import datetime

from sqlalchemy.orm import Session

from app.models import Job
from app.repositories import jobs as job_repo
from app.services import consent_service, report_service


def run_once(db: Session, now: datetime) -> Job | None:
    """Process one due job; None if there is nothing to do."""
    job = job_repo.claim_next_due(db, now)
    if job is None:
        db.rollback()
        return None
    job_id = job.id
    job.attempts += 1
    job.updated_at = now
    try:
        if not consent_service.allows(db, job.student_id, job.purpose):
            job.status = "cancelled"  # consent re-checked at run time, not only when queued
        elif job.kind == "recompute_report":
            report_service.recompute(db, job.student_id, job.academic_year, now)
            job.status = "done"
        else:
            job.status, job.last_error = "failed", f"unsupported job kind {job.kind}"
        db.commit()
    except Exception as exc:  # the job's effect is rolled back; the failure is recorded
        db.rollback()
        job = db.get(Job, job_id)
        job.status, job.last_error, job.updated_at = "failed", type(exc).__name__, now
        db.commit()
    return job
