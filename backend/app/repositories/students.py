"""Queries on students."""

from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Student


def get(db: Session, student_id: str) -> Student | None:
    return db.get(Student, student_id)


def list_in_school(db: Session, school_id: str) -> list[Student]:
    return list(db.scalars(select(Student).where(Student.school_id == school_id).order_by(Student.user_id)))


def list_in_classes(db: Session, class_ids: Iterable[str]) -> list[Student]:
    return list(db.scalars(select(Student).where(Student.class_id.in_(list(class_ids)))
                           .order_by(Student.user_id)))


def list_by_ids(db: Session, student_ids: Iterable[str]) -> list[Student]:
    return list(db.scalars(select(Student).where(Student.user_id.in_(list(student_ids)))
                           .order_by(Student.user_id)))


def lock_for_share(db: Session, student_id: str) -> Student | None:
    """Read the student row with a shared lock until the transaction ends, so
    a class change or transfer cannot slip in between check and insert (1.7)."""
    return db.scalars(select(Student).where(Student.user_id == student_id).with_for_update(read=True)).first()
