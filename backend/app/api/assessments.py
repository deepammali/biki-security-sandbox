"""Routes for assessments (feature 22) and submissions (features 23, 24)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Path
from sqlalchemy.orm import Session

from app.api.deps import current_actor
from app.api.schemas import AssessmentDetailOut, AssessmentItemOut, AssessmentSummary
from app.core import clock
from app.core.db import get_db
from app.services import assessment_service
from app.services.policy import Actor

router = APIRouter(tags=["assessments"])

AssessmentId = Annotated[str, Path(pattern=r"^ASM-[0-9]{3,}$")]


@router.get("/assessments", response_model=list[AssessmentSummary])
def list_assessments(db: Session = Depends(get_db), actor: Actor = Depends(current_actor)):
    return assessment_service.list_visible(db, actor)


@router.get("/assessments/{assessment_id}", response_model=AssessmentDetailOut)
def get_assessment(assessment_id: AssessmentId, db: Session = Depends(get_db),
                   actor: Actor = Depends(current_actor)):
    detail = assessment_service.get(db, actor, assessment_id, clock.now())
    a = detail.assessment
    return AssessmentDetailOut(id=a.id, title=a.title, subject_id=a.subject_id, class_id=a.class_id,
                               max_score=a.max_score, published_at=a.published_at,
                               items=[AssessmentItemOut.model_validate(i) for i in detail.items])


@router.get("/assessments/{assessment_id}/answer-keys", response_model=dict[str, str])
def get_answer_keys(assessment_id: AssessmentId, db: Session = Depends(get_db),
                    actor: Actor = Depends(current_actor)):
    """Teachers of the class only."""
    return assessment_service.answer_keys(db, actor, assessment_id, clock.now())
