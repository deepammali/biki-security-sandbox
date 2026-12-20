"""Routes for student records (features 9, 10) and score corrections (24).

Each route only: validates the id format, calls the records service with
the caller's Actor, and shapes the answer with a fixed response model.
Denied and missing records both become 404 (DESIGN_DECISIONS 3.5).
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path
from sqlalchemy.orm import Session

from app.api.deps import current_actor
from app.api.schemas import CorrectionRequest, Report, ResultItem, StudentSummary, SubmissionDetail
from app.core import clock
from app.core.db import get_db
from app.services import correction_service, records_service
from app.services.policy import Actor

router = APIRouter(tags=["records"])

StudentId = Annotated[str, Path(pattern=r"^STU-[0-9]{3,}$")]
SubmissionId = Annotated[str, Path(pattern=r"^SUB-[0-9]{3,}$")]
ReportId = Annotated[str, Path(pattern=r"^LIR-[0-9]{3,}$")]


@router.get("/students", response_model=list[StudentSummary])
def list_students(db: Session = Depends(get_db), actor: Actor = Depends(current_actor)):
    """Only the students the caller may see (own / class / children / school)."""
    return records_service.list_students(db, actor)


@router.get("/students/{student_id}", response_model=StudentSummary)
def get_student(student_id: StudentId, db: Session = Depends(get_db),
                actor: Actor = Depends(current_actor)):
    return records_service.get_student(db, actor, student_id, clock.now())


@router.get("/students/{student_id}/results", response_model=list[ResultItem])
def list_results(student_id: StudentId, db: Session = Depends(get_db),
                 actor: Actor = Depends(current_actor)):
    return records_service.list_results(db, actor, student_id, clock.now())


@router.get("/students/{student_id}/reports", response_model=list[Report])
def list_reports(student_id: StudentId, db: Session = Depends(get_db),
                 actor: Actor = Depends(current_actor)):
    return records_service.list_reports(db, actor, student_id, clock.now())


@router.get("/submissions/{submission_id}", response_model=SubmissionDetail)
def get_submission(submission_id: SubmissionId, db: Session = Depends(get_db),
                   actor: Actor = Depends(current_actor)):
    return records_service.get_submission(db, actor, submission_id, clock.now())


@router.get("/reports/{report_id}", response_model=Report)
def get_report(report_id: ReportId, db: Session = Depends(get_db),
               actor: Actor = Depends(current_actor)):
    return records_service.get_report(db, actor, report_id, clock.now())


@router.post("/submissions/{submission_id}/corrections", response_model=ResultItem)
def correct_score(submission_id: SubmissionId, body: CorrectionRequest, db: Session = Depends(get_db),
                  actor: Actor = Depends(current_actor)):
    """Feature 24: a teacher of the class corrects an official score, with a
    reason and the version they saw (409 if it changed meanwhile)."""
    try:
        return correction_service.correct(db, actor, submission_id, body.official_score, body.reason,
                                          body.expected_version, clock.now())
    except correction_service.VersionConflict:
        raise HTTPException(status_code=409, detail="changed by someone else; reload and try again")
    except correction_service.ScoreOutOfRange:
        raise HTTPException(status_code=422, detail="score exceeds the assessment maximum")
