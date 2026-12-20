"""Queries on students."""

from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Student, User

# An erased account's pseudonymous shell is never returned as a student (1.17a).
NOT_ERASED = Student.user_id.in_(select(User.id).where(User.status != "erased"))


def get(db: Session, student_id: str) -> Student | None:
    return db.scalars(select(Student).where(Student.user_id == student_id, NOT_ERASED)).first()


def list_in_school(db: Session, school_id: str) -> list[Student]:
    return list(db.scalars(select(Student).where(Student.school_id == school_id, NOT_ERASED).order_by(Student.user_id)))


def list_in_classes(db: Session, class_ids: Iterable[str]) -> list[Student]:
    return list(db.scalars(select(Student).where(Student.class_id.in_(list(class_ids)), NOT_ERASED)
                           .order_by(Student.user_id)))


def list_by_ids(db: Session, student_ids: Iterable[str]) -> list[Student]:
    return list(db.scalars(select(Student).where(Student.user_id.in_(list(student_ids)), NOT_ERASED)
                           .order_by(Student.user_id)))


def lock_for_submission(db: Session, student_id: str) -> Student | None:
    """Lock the student row until the transaction ends (FOR NO KEY UPDATE).

    - A class change or transfer cannot slip in between the enrolment check
      and the insert (1.7).
    - Two submissions by the same student run one after the other, so a
      resend that arrives while the original is still being saved waits and
      is then answered as a retry (3.12 D72). Other tables' foreign-key
      checks on the student are not blocked.
    """
    return db.scalars(select(Student).where(Student.user_id == student_id)
                      .with_for_update(key_share=True)).first()
