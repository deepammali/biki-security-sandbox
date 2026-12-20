"""Queries on submissions. Each row comes with its assessment's class, which
the permission check needs (a submission belongs to that class)."""

from sqlalchemy import delete, func, select, update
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


def find_by_request(db: Session, student_id: str, logical_request_id: str) -> Submission | None:
    """The retry key is unique per student (1.11)."""
    return db.scalars(select(Submission).where(Submission.student_id == student_id,
                                               Submission.logical_request_id == logical_request_id)).first()


def attempts_used(db: Session, student_id: str, assessment_id: str) -> int:
    return db.scalar(select(func.count()).select_from(Submission).where(
        Submission.student_id == student_id, Submission.assessment_id == assessment_id))


def add(db: Session, submission: Submission) -> None:
    db.add(submission)
    db.flush()  # surfaces a unique-constraint clash here, inside the transaction


def scores_for_student(db: Session, student_id: str) -> list[tuple[int, object]]:
    """(official score, assessment published_at) for every submission of a student."""
    rows = db.execute(
        select(Submission.official_score, Assessment.published_at)
        .join(Assessment, Assessment.id == Submission.assessment_id)
        .where(Submission.student_id == student_id)
    ).all()
    return [(r[0], r[1]) for r in rows]


def update_score_if_version(db: Session, submission_id: str, expected_version: int, new_score: int,
                            actor_id: str, now) -> bool:
    """Optimistic concurrency (1.19): change the score only if nobody changed
    the row since the caller read `expected_version`. False = conflict."""
    result = db.execute(
        update(Submission)
        .where(Submission.id == submission_id, Submission.version == expected_version)
        .values(official_score=new_score, version=Submission.version + 1,
                last_updated_by=actor_id, updated_at=now)
        .execution_options(synchronize_session=False)
    )
    return result.rowcount == 1


def delete_for_student(db: Session, student_id: str) -> int:
    return db.execute(delete(Submission).where(Submission.student_id == student_id)).rowcount
