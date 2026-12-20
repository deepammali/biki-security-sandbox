"""Queries on tutor conversations."""

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.models import AiInteraction


def delete_for_student(db: Session, student_id: str) -> int:
    return db.execute(delete(AiInteraction).where(AiInteraction.student_id == student_id)).rowcount
