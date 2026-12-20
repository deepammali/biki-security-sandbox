"""Learning reports stay consistent with official scores (DESIGN_DECISIONS
1.12, 1.23, 1.29 C13).

- Any change to a student's scores marks that year's report stale and queues
  a recompute job, in the SAME transaction as the change: if the change
  fails, neither happens; if it commits, the recompute cannot be lost.
- The worker (feature 25) recomputes: mean of the student's official scores
  in that academic year.
"""

from datetime import datetime

from sqlalchemy.orm import Session

from app.repositories import jobs as job_repo
from app.repositories import reports as report_repo


def mark_stale_and_queue(db: Session, student_id: str, academic_year: str, now: datetime) -> None:
    """Stage both writes; the caller's transaction commits them."""
    report = report_repo.get_for_year(db, student_id, academic_year)
    if report is not None and not report.is_stale:
        report.is_stale, report.stale_since = True, now
    job_repo.enqueue(db, student_id, "recompute_report", "learning_analytics", academic_year, now, now)
