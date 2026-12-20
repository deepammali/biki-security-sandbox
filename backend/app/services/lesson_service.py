"""Lessons (feature 29; DESIGN_DECISIONS 1.20; INC-007).

Lesson text is untrusted content: it is stored exactly as written and
returned as a JSON string. The API never turns it into HTML; the React app
renders it as plain text (2.2). Teachers create lessons for classes they
teach; the class's students and teachers, and the school's admin, read them.
"""

from datetime import datetime

from sqlalchemy.orm import Session

from app.models import Lesson
from app.repositories import lessons as lesson_repo
from app.repositories import profiles as profile_repo
from app.repositories.ids import next_id
from app.services.authz_service import RecordNotFound, authorize
from app.services.policy import Actor, Resource


def class_resource(db: Session, class_id: str) -> Resource:
    school_class = profile_repo.get_class(db, class_id)
    if school_class is None:
        raise RecordNotFound
    return Resource("class", class_id, school_id=school_class.school_id, class_id=class_id)


def lesson_resource(lesson: Lesson) -> Resource:
    return Resource("lesson", lesson.id, school_id=lesson.school_id, class_id=lesson.class_id)


def create(db: Session, actor: Actor, class_id: str, title: str, body: str, now: datetime) -> Lesson:
    target = class_resource(db, class_id)
    authorize(db, actor, "create_lesson", target, now)
    lesson = Lesson(id=next_id(db, "LSN"), school_id=target.school_id, class_id=class_id,
                    author_id=actor.user_id, title=title, body=body, created_at=now)
    lesson_repo.add(db, lesson)
    db.commit()
    return lesson


def list_for_class(db: Session, actor: Actor, class_id: str, now: datetime) -> list[Lesson]:
    authorize(db, actor, "view_lesson", class_resource(db, class_id), now)
    return lesson_repo.list_for_class(db, class_id)


def get(db: Session, actor: Actor, lesson_id: str, now: datetime) -> Lesson:
    lesson = lesson_repo.get(db, lesson_id)
    if lesson is None:
        raise RecordNotFound
    authorize(db, actor, "view_lesson", lesson_resource(lesson), now)
    return lesson
