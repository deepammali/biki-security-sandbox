"""Routes for guardian links, consent and the guardian summary (features 13, 14, 17)."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Response
from sqlalchemy.orm import Session

from app.api.deps import current_actor
from app.api.schemas import (ChildSummaryOut, ClaimLinkRequest, ConsentResponse, ConsentUpdate,
                             ErasureRequest, LinkRequest, PendingClaim)
from app.core import clock
from app.core.db import get_db
from app.services import consent_service, erasure_service, guardian_link_service, summary_service
from app.services.consent_service import ConsentView
from app.services.policy import Actor

router = APIRouter(tags=["guardians and consent"])

StudentId = Annotated[str, Path(pattern=r"^STU-[0-9]{3,}$")]


def shaped(v: ConsentView) -> ConsentResponse:
    rows = None if v.rows is None else [
        {"guardian_id": r.guardian_id, "tutoring": r.tutoring,
         "assessment_processing": r.assessment_processing,
         "learning_analytics": r.learning_analytics, "updated_at": r.updated_at} for r in v.rows]
    return ConsentResponse(student_id=v.student_id, effective=v.effective, by_guardian=rows)


@router.post("/guardian/links", status_code=202)
def claim_link(body: ClaimLinkRequest, db: Session = Depends(get_db),
               actor: Actor = Depends(current_actor)):
    """A guardian claims a child. Always 202: the answer never reveals whether
    the student exists or was already claimed. Grants nothing until verified."""
    guardian_link_service.claim(db, actor, body.student_id, clock.now())
    return {"detail": "claim recorded; pending verification by the school"}


@router.get("/admin/guardian-links/pending", response_model=list[PendingClaim])
def pending_links(db: Session = Depends(get_db), actor: Actor = Depends(current_actor)):
    return guardian_link_service.pending(db, actor, clock.now())


@router.post("/admin/guardian-links/verify", status_code=204)
def verify_link(body: LinkRequest, db: Session = Depends(get_db), actor: Actor = Depends(current_actor)):
    guardian_link_service.verify(db, actor, body.guardian_id, body.student_id, clock.now())
    return Response(status_code=204)


@router.post("/admin/guardian-links/reject", status_code=204)
def reject_link(body: LinkRequest, db: Session = Depends(get_db), actor: Actor = Depends(current_actor)):
    try:
        guardian_link_service.reject(db, actor, body.guardian_id, body.student_id, clock.now())
    except guardian_link_service.AlreadyVerified:
        raise HTTPException(status_code=409, detail="link already verified")
    return Response(status_code=204)


@router.get("/students/{student_id}/consent", response_model=ConsentResponse, response_model_exclude_none=True)
def get_consent(student_id: StudentId, db: Session = Depends(get_db), actor: Actor = Depends(current_actor)):
    return shaped(consent_service.view(db, actor, student_id, clock.now()))


@router.put("/students/{student_id}/consent", response_model=ConsentResponse, response_model_exclude_none=True)
def update_consent(student_id: StudentId, body: ConsentUpdate, db: Session = Depends(get_db),
                   actor: Actor = Depends(current_actor)):
    """A verified guardian states all three purposes (granted or withdrawn)."""
    return shaped(consent_service.update(db, actor, student_id, body.model_dump(), clock.now()))


@router.get("/guardian/summary", response_model=list[ChildSummaryOut])
def guardian_summary(db: Session = Depends(get_db), actor: Actor = Depends(current_actor)):
    """Feature 17: one approved summary per verified child."""
    return summary_service.for_guardian(db, actor, clock.now())


@router.post("/students/{student_id}/erasure-request", status_code=202)
def request_erasure(student_id: StudentId, body: ErasureRequest, db: Session = Depends(get_db),
                    actor: Actor = Depends(current_actor)):
    """P8: a verified guardian asks the school to erase their child's data."""
    erasure_service.request(db, actor, student_id, body.reason, clock.now())
    return {"detail": "erasure requested; the school will export the official record and erase"}


@router.post("/admin/students/{student_id}/erase")
def erase_student(student_id: StudentId, body: ErasureRequest, db: Session = Depends(get_db),
                  actor: Actor = Depends(current_actor)):
    """School admin, after exporting the official record (1.17b)."""
    try:
        counts = erasure_service.erase(db, actor, student_id, body.reason, clock.now())
    except erasure_service.ExportRequired:
        raise HTTPException(status_code=409, detail="export the official record first (within 24 hours)")
    return {"student_id": student_id, "status": "erased", "deleted": counts}
