"""Routes for reading student records (features 9, 10).

Each route only: validates the id format, calls the records service with
the caller's Actor, and shapes the answer with a fixed response model.
Denied and missing records both become 404 (DESIGN_DECISIONS 3.5).
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Path
from sqlalchemy.orm import Session

from app.api.deps import current_actor
from app.api.schemas import Report, ResultItem, StudentSummary, SubmissionDetail
from app.core import clock
from app.core.db import get_db
from app.services import records_service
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
