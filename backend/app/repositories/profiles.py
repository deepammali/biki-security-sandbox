"""Queries that describe an account for the permission check."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import GuardianStudent, SchoolAdmin, Student, Teacher, TeacherClass


def student(db: Session, user_id: str) -> Student | None:
    return db.get(Student, user_id)


def teacher_school_and_classes(db: Session, user_id: str) -> tuple[str | None, set[str]]:
    teacher = db.get(Teacher, user_id)
    classes = set(db.scalars(select(TeacherClass.class_id).where(TeacherClass.teacher_id == user_id)))
    return (teacher.school_id if teacher else None), classes


def verified_child_ids(db: Session, guardian_id: str) -> set[str]:
    """Only verified links count (1.27)."""
    return set(db.scalars(
        select(GuardianStudent.student_id)
        .where(GuardianStudent.guardian_id == guardian_id, GuardianStudent.verified_at.is_not(None))
    ))


def school_admin_school(db: Session, user_id: str) -> str | None:
    admin = db.get(SchoolAdmin, user_id)
    return admin.school_id if admin else None
