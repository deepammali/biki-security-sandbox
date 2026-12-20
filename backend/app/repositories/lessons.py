"""Queries on lessons and their files."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Lesson, LessonFile


def get(db: Session, lesson_id: str) -> Lesson | None:
    return db.get(Lesson, lesson_id)


def list_for_class(db: Session, class_id: str) -> list[Lesson]:
    return list(db.scalars(select(Lesson).where(Lesson.class_id == class_id).order_by(Lesson.created_at, Lesson.id)))


def add(db: Session, lesson: Lesson) -> None:
    db.add(lesson)


def get_file(db: Session, file_id: str) -> LessonFile | None:
    return db.get(LessonFile, file_id)


def files_for_lesson(db: Session, lesson_id: str) -> list[LessonFile]:
    return list(db.scalars(select(LessonFile).where(LessonFile.lesson_id == lesson_id).order_by(LessonFile.id)))


def add_file(db: Session, lesson_file: LessonFile) -> None:
    db.add(lesson_file)
