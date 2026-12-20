"""Queries on role profiles (students, teachers, guardians, admins) and
teacher-class links."""

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models import (GuardianStudent, Lesson, PlatformAdmin, SchoolAdmin, SchoolClass, Student, Teacher,
                        TeacherClass, User)


def student(db: Session, user_id: str) -> Student | None:
    return db.get(Student, user_id)


def teacher(db: Session, user_id: str) -> Teacher | None:
    return db.get(Teacher, user_id)


def teacher_school_and_classes(db: Session, user_id: str) -> tuple[str | None, set[str]]:
    found = db.get(Teacher, user_id)
    classes = set(db.scalars(select(TeacherClass.class_id).where(TeacherClass.teacher_id == user_id)))
    return (found.school_id if found else None), classes


def verified_child_ids(db: Session, guardian_id: str) -> set[str]:
    """Only verified links count (1.27)."""
    return set(db.scalars(
        select(GuardianStudent.student_id)
        .where(GuardianStudent.guardian_id == guardian_id, GuardianStudent.verified_at.is_not(None))
    ))


def school_admin_school(db: Session, user_id: str) -> str | None:
    admin = db.get(SchoolAdmin, user_id)
    return admin.school_id if admin else None


def school_of(db: Session, user: User) -> str | None:
    """The school an account belongs to; guardians and the platform admin have none."""
    if user.role == "student":
        found = db.get(Student, user.id)
    elif user.role == "teacher":
        found = db.get(Teacher, user.id)
    elif user.role == "school_admin":
        found = db.get(SchoolAdmin, user.id)
    else:
        return None
    return found.school_id if found else None


def get_class(db: Session, class_id: str) -> SchoolClass | None:
    return db.get(SchoolClass, class_id)


def add(db: Session, profile: Student | Teacher | SchoolAdmin | PlatformAdmin) -> None:
    db.add(profile)


def teacher_has_class(db: Session, teacher_id: str, class_id: str) -> bool:
    return db.get(TeacherClass, (teacher_id, class_id)) is not None


def add_teacher_class(db: Session, link: TeacherClass) -> None:
    db.add(link)


def school_admin(db: Session, user_id: str) -> SchoolAdmin | None:
    return db.get(SchoolAdmin, user_id)


def teacher_lesson_count(db: Session, teacher_id: str) -> int:
    return db.scalar(select(func.count()).select_from(Lesson).where(Lesson.author_id == teacher_id))


def remove_teacher(db: Session, teacher_id: str) -> None:
    """Delete a teacher profile and its class links (links first: foreign keys)."""
    db.execute(delete(TeacherClass).where(TeacherClass.teacher_id == teacher_id))
    db.execute(delete(Teacher).where(Teacher.user_id == teacher_id))


def remove_school_admin(db: Session, user_id: str) -> None:
    db.execute(delete(SchoolAdmin).where(SchoolAdmin.user_id == user_id))


def school_admin_ids(db: Session, school_id: str) -> list[str]:
    return list(db.scalars(select(SchoolAdmin.user_id).where(SchoolAdmin.school_id == school_id)
                           .order_by(SchoolAdmin.user_id)))
