"""Queries on guardian links."""

from datetime import datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import GuardianStudent, Student


def verified_guardian_ids(db: Session, student_id: str) -> list[str]:
    """Guardians whose link to this student has been verified (1.27)."""
    return list(db.scalars(
        select(GuardianStudent.guardian_id)
        .where(GuardianStudent.student_id == student_id, GuardianStudent.verified_at.is_not(None))
        .order_by(GuardianStudent.guardian_id)
    ))


def get_link(db: Session, guardian_id: str, student_id: str) -> GuardianStudent | None:
    return db.get(GuardianStudent, (guardian_id, student_id))


def add_link(db: Session, link: GuardianStudent) -> None:
    db.add(link)


def delete_link(db: Session, guardian_id: str, student_id: str) -> None:
    db.execute(delete(GuardianStudent).where(GuardianStudent.guardian_id == guardian_id,
                                             GuardianStudent.student_id == student_id))


def pending_in_school(db: Session, school_id: str) -> list[GuardianStudent]:
    """Unverified claims for students of one school, oldest first."""
    return list(db.scalars(
        select(GuardianStudent)
        .join(Student, Student.user_id == GuardianStudent.student_id)
        .where(Student.school_id == school_id, GuardianStudent.verified_at.is_(None))
        .order_by(GuardianStudent.claimed_at)
    ))


def mark_verified(link: GuardianStudent, verifier_id: str, now: datetime) -> None:
    link.verified_at = now
    link.verified_by = verifier_id
