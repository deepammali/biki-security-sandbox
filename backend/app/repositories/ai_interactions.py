"""Queries on tutor conversations."""

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models import AiInteraction


def delete_for_student(db: Session, student_id: str) -> int:
    return db.execute(delete(AiInteraction).where(AiInteraction.student_id == student_id)).rowcount


def add(db: Session, interaction: AiInteraction) -> None:
    db.add(interaction)


def count_since(db: Session, student_id: str, since) -> int:
    return db.scalar(select(func.count()).select_from(AiInteraction).where(
        AiInteraction.student_id == student_id, AiInteraction.created_at > since))


def list_for_student(db: Session, student_id: str) -> list[AiInteraction]:
    return list(db.scalars(select(AiInteraction).where(AiInteraction.student_id == student_id)
                           .order_by(AiInteraction.created_at, AiInteraction.id)))


def get(db: Session, interaction_id: str) -> AiInteraction | None:
    return db.get(AiInteraction, interaction_id)


def recent_for_student(db: Session, student_id: str, limit: int) -> list[AiInteraction]:
    return list(db.scalars(select(AiInteraction).where(AiInteraction.student_id == student_id)
                           .order_by(AiInteraction.created_at.desc(), AiInteraction.id.desc()).limit(limit)))
