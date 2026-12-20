"""Queries on learning reports."""

from sqlalchemy import delete, select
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
