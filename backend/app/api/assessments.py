"""Routes for assessments (feature 22) and submissions (features 23, 24)."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Response
from sqlalchemy.orm import Session

from app.api.deps import current_actor
from app.api.schemas import (AssessmentDetailOut, AssessmentItemOut, AssessmentSummary, ResultItem,
                             SubmitRequest, SubmitResponse)
from app.core import clock
from app.core.db import get_db
from app.services import assessment_service, submission_service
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


SUBMIT_ERRORS = {
    submission_service.NotOpenYet: (409, "assessment is not open yet"),
    submission_service.ConsentRequired: (403, "guardian consent required for assessment processing"),
    submission_service.AttemptLimitReached: (409, "attempt limit reached"),
    submission_service.RequestConflict: (409, "conflicting answers for an existing request id"),
    submission_service.UnknownItems: (422, "answers refer to unknown questions"),
}


@router.post("/assessments/{assessment_id}/submissions", response_model=SubmitResponse,
             status_code=201)
def submit(assessment_id: AssessmentId, body: SubmitRequest, response: Response,
           db: Session = Depends(get_db), actor: Actor = Depends(current_actor)):
    """Explicit outcomes for the offline queue (feature 27): 201 created,
    200 already stored (a retry), 409 conflict / limit / not open, 403 no
    consent. Failed responses stay failed: nothing is stored."""
    try:
        result = submission_service.submit(db, actor, assessment_id, body.logical_request_id,
                                           body.answers, clock.now())
    except tuple(SUBMIT_ERRORS) as exc:
        status, detail = SUBMIT_ERRORS[type(exc)]
        raise HTTPException(status_code=status, detail=detail)
    if not result.created:
        response.status_code = 200
    return SubmitResponse(outcome="created" if result.created else "already_stored",
                          submission=ResultItem.model_validate(result.submission))
