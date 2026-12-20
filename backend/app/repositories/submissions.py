"""Queries on submissions. Each row comes with its assessment's class, which
the permission check needs (a submission belongs to that class)."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Assessment, Submission


def get_with_class(db: Session, submission_id: str) -> tuple[Submission, str] | None:
    row = db.execute(
        select(Submission, Assessment.class_id)
        .join(Assessment, Assessment.id == Submission.assessment_id)
        .where(Submission.id == submission_id)
    ).first()
    return (row[0], row[1]) if row else None


def list_for_student_with_class(db: Session, student_id: str) -> list[tuple[Submission, str]]:
    rows = db.execute(
        select(Submission, Assessment.class_id)
        .join(Assessment, Assessment.id == Submission.assessment_id)
        .where(Submission.student_id == student_id)
        .order_by(Submission.submitted_at, Submission.id)
    ).all()
    return [(r[0], r[1]) for r in rows]
