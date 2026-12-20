"""Routes for lessons (feature 29) and lesson files (feature 30)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Path
from sqlalchemy.orm import Session

from app.api.deps import current_actor
from app.api.schemas import CreateLessonRequest, LessonOut
from app.core import clock
from app.core.db import get_db
from app.services import lesson_service
from app.services.policy import Actor

router = APIRouter(tags=["lessons"])

ClassId = Annotated[str, Path(pattern=r"^CLS-[0-9]{3,}$")]
LessonId = Annotated[str, Path(pattern=r"^LSN-[0-9]{3,}$")]


@router.post("/lessons", status_code=201, response_model=LessonOut)
def create_lesson(body: CreateLessonRequest, db: Session = Depends(get_db), actor: Actor = Depends(current_actor)):
    return lesson_service.create(db, actor, body.class_id, body.title, body.body, clock.now())


@router.get("/classes/{class_id}/lessons", response_model=list[LessonOut])
def list_lessons(class_id: ClassId, db: Session = Depends(get_db), actor: Actor = Depends(current_actor)):
    return lesson_service.list_for_class(db, actor, class_id, clock.now())


@router.get("/lessons/{lesson_id}", response_model=LessonOut)
def get_lesson(lesson_id: LessonId, db: Session = Depends(get_db), actor: Actor = Depends(current_actor)):
    return lesson_service.get(db, actor, lesson_id, clock.now())
