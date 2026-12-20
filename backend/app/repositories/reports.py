"""Queries on learning reports."""

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.models import LearningReport


def get(db: Session, report_id: str) -> LearningReport | None:
    return db.get(LearningReport, report_id)


def list_for_student(db: Session, student_id: str) -> list[LearningReport]:
    return list(db.scalars(select(LearningReport).where(LearningReport.student_id == student_id)
                           .order_by(LearningReport.academic_year)))


def get_for_year(db: Session, student_id: str, academic_year: str) -> LearningReport | None:
    return db.scalars(select(LearningReport).where(LearningReport.student_id == student_id,
                                                   LearningReport.academic_year == academic_year)).first()


def add(db: Session, report: LearningReport) -> None:
    db.add(report)


def stale_years(db: Session, student_id: str) -> list[str]:
    return list(db.scalars(select(LearningReport.academic_year).where(
        LearningReport.student_id == student_id, LearningReport.is_stale.is_(True))))


def delete_for_student(db: Session, student_id: str) -> int:
    return db.execute(delete(LearningReport).where(LearningReport.student_id == student_id)).rowcount


def lock_for_year(db: Session, student_id: str, academic_year: str) -> LearningReport | None:
    """Lock the report row until the transaction ends (worker recompute)."""
    return db.scalars(select(LearningReport).where(LearningReport.student_id == student_id,
                                                   LearningReport.academic_year == academic_year)
                      .with_for_update()).first()


def mark_stale(db: Session, student_id: str, academic_year: str, now) -> None:
    """Always a real UPDATE, so it waits for a recompute holding the row lock
    and is applied after it, instead of being skipped or overwritten."""
    db.execute(update(LearningReport)
               .where(LearningReport.student_id == student_id, LearningReport.academic_year == academic_year)
               .values(is_stale=True, stale_since=func.coalesce(LearningReport.stale_since, now))
               .execution_options(synchronize_session=False))


def mark_all_stale(db: Session, now) -> list[tuple[str, str]]:
    """Every report becomes stale (after a restore); returns (student, year) pairs."""
    pairs = [(r.student_id, r.academic_year) for r in db.scalars(select(LearningReport))]
    db.execute(update(LearningReport).values(is_stale=True, stale_since=func.coalesce(LearningReport.stale_since, now))
               .execution_options(synchronize_session=False))
    return pairs
