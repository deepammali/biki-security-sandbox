"""Queries on the background job queue (DESIGN_DECISIONS 1.23)."""

from datetime import datetime

from sqlalchemy import select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import Job


def enqueue(db: Session, student_id: str, kind: str, purpose: str, academic_year: str | None,
            run_after: datetime, now: datetime) -> None:
    """Add a pending job unless an identical one is already pending (C17:
    at most one pending job per student, kind, purpose and year)."""
    db.execute(
        insert(Job)
        .values(student_id=student_id, kind=kind, purpose=purpose, academic_year=academic_year,
                status="pending", run_after=run_after, created_at=now, updated_at=now)
        # The predicate must be literal SQL, not a bound parameter: once the
        # driver prepares the statement (after 5 uses on a connection),
        # PostgreSQL can no longer match a parameter to the partial index
        # (found by the restore-replay test, 3.18).
        .on_conflict_do_nothing(index_elements=["student_id", "kind", "purpose", "academic_year"],
                                index_where=text("status = 'pending'"))
    )


def claim_next_due(db: Session, now: datetime) -> Job | None:
    """The oldest due pending job, locked so two workers never take the same one."""
    job = db.scalars(
        select(Job).where(Job.status == "pending", Job.run_after <= now)
        .order_by(Job.run_after, Job.id).limit(1).with_for_update(skip_locked=True)
    ).first()
    return job


def cancel_pending(db: Session, student_id: str, purpose: str, kinds: tuple[str, ...],
                   now: datetime) -> int:
    """Cancel this student's pending jobs of these kinds for one purpose."""
    result = db.execute(update(Job).where(Job.student_id == student_id, Job.purpose == purpose,
                                          Job.kind.in_(kinds), Job.status == "pending")
                        .values(status="cancelled", updated_at=now)
                        .execution_options(synchronize_session=False))
    return result.rowcount


def cancel_all_pending(db: Session, student_id: str, now: datetime) -> int:
    return db.execute(update(Job).where(Job.student_id == student_id, Job.status == "pending")
                      .values(status="cancelled", updated_at=now)
                      .execution_options(synchronize_session=False)).rowcount
