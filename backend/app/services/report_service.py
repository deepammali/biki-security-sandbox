"""Learning reports stay consistent with official scores (DESIGN_DECISIONS
1.12, 1.23, 1.29 C13).

- Any change to a student's scores marks that year's report stale and queues
  a recompute job, in the SAME transaction as the change: if the change
  fails, neither happens; if it commits, the recompute cannot be lost.
- The worker (feature 25) recomputes: mean of the student's official scores
  in that academic year.
"""

from datetime import datetime
from decimal import Decimal

from sqlalchemy.orm import Session

from app.core.academic import academic_year
from app.models import LearningReport
from app.repositories import jobs as job_repo
from app.repositories import reports as report_repo
from app.repositories import submissions as submission_repo
from app.repositories.ids import next_id


def mark_stale_and_queue(db: Session, student_id: str, academic_year: str, now: datetime) -> None:
    """Stage both writes; the caller's transaction commits them."""
    report_repo.mark_stale(db, student_id, academic_year, now)
    job_repo.enqueue(db, student_id, "recompute_report", "learning_analytics", academic_year, now, now)


def recompute(db: Session, student_id: str, year: str, now: datetime) -> LearningReport | None:
    """Rebuild one yearly report from the official scores (no commit here).

    The report row is locked FIRST, so a correction arriving meanwhile waits
    and marks the report stale again after this commit (3.17 E4)."""
    report = report_repo.lock_for_year(db, student_id, year)
    scores = [score for score, published in submission_repo.scores_for_student(db, student_id)
              if academic_year(published) == year]
    if not scores:
        return None  # nothing to report on for that year
    mean_score = Decimal(sum(scores)) / len(scores)
    if report is None:
        report = LearningReport(id=next_id(db, "LIR"), student_id=student_id, academic_year=year, version=0)
        report_repo.add(db, report)
    report.mean_score = mean_score.quantize(Decimal("0.01"))
    report.summary = f"Mean of {len(scores)} official scores in {year}."
    report.version = (report.version or 0) + 1
    report.computed_at = now
    report.is_stale, report.stale_since = False, None
    return report
