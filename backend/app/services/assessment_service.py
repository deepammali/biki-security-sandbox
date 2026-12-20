"""Viewing assessments (feature 22).

Students see their own class's assessments with questions and points, never
the answer keys. Teachers of the class may also read the answer keys
(view_answer_keys); school admins see their school's assessments but not
the keys (P1).
"""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.orm import Session

from app.models import Assessment, AssessmentItem
from app.repositories import assessments as assessment_repo
from app.services.authz_service import RecordNotFound, authorize
from app.services.policy import Actor, Resource, can


@dataclass
class AssessmentDetail:
    assessment: Assessment
    items: list[AssessmentItem]


def resource(assessment: Assessment) -> Resource:
    return Resource("assessment", assessment.id, school_id=assessment.school_id,
                    class_id=assessment.class_id)


def load(db: Session, assessment_id: str) -> Assessment:
    assessment = assessment_repo.get(db, assessment_id)
    if assessment is None:
        raise RecordNotFound
    return assessment


def list_visible(db: Session, actor: Actor) -> list[Assessment]:
    if actor.role == "student" and actor.class_id:
        candidates = assessment_repo.list_in_classes(db, [actor.class_id])
    elif actor.role == "teacher":
        candidates = assessment_repo.list_in_classes(db, actor.class_ids)
    elif actor.role == "school_admin" and actor.school_id:
        candidates = assessment_repo.list_in_school(db, actor.school_id)
    else:
        candidates = []
    return [a for a in candidates if can(actor, "view_assessment", resource(a))]


def get(db: Session, actor: Actor, assessment_id: str, now: datetime) -> AssessmentDetail:
    assessment = load(db, assessment_id)
    authorize(db, actor, "view_assessment", resource(assessment), now)
    return AssessmentDetail(assessment, assessment_repo.items(db, assessment_id))


def answer_keys(db: Session, actor: Actor, assessment_id: str, now: datetime) -> dict[str, str]:
    assessment = load(db, assessment_id)
    authorize(db, actor, "view_answer_keys", resource(assessment), now)
    return assessment_repo.answer_keys(db, assessment_id)
