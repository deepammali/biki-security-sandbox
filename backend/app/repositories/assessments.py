"""Queries on assessments, their items and (separately) their answer keys."""

from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Assessment, AssessmentItem, AssessmentItemAnswerKey


def get(db: Session, assessment_id: str) -> Assessment | None:
    return db.get(Assessment, assessment_id)


def list_in_classes(db: Session, class_ids: Iterable[str]) -> list[Assessment]:
    return list(db.scalars(select(Assessment).where(Assessment.class_id.in_(list(class_ids)))
                           .order_by(Assessment.id)))


def list_in_school(db: Session, school_id: str) -> list[Assessment]:
    return list(db.scalars(select(Assessment).where(Assessment.school_id == school_id)
                           .order_by(Assessment.id)))


def items(db: Session, assessment_id: str) -> list[AssessmentItem]:
    """Questions and points only: never joined to the answer keys."""
    return list(db.scalars(select(AssessmentItem).where(AssessmentItem.assessment_id == assessment_id)
                           .order_by(AssessmentItem.position)))


def answer_keys(db: Session, assessment_id: str) -> dict[str, str]:
    """item id -> correct answer. Only the marking code and teachers'
    answer-key view call this (DESIGN_DECISIONS 1.18)."""
    rows = db.execute(
        select(AssessmentItemAnswerKey.item_id, AssessmentItemAnswerKey.answer_key)
        .join(AssessmentItem, AssessmentItem.id == AssessmentItemAnswerKey.item_id)
        .where(AssessmentItem.assessment_id == assessment_id)
    ).all()
    return {item_id: key for item_id, key in rows}
