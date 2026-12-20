"""Routes for role-limited exports (feature 18)."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.api.deps import current_actor
from app.api.schemas import ClassExportRequest
from app.core import clock
from app.core.db import get_db
from app.services import export_service
from app.services.policy import Actor

router = APIRouter(prefix="/exports", tags=["exports"])

StudentId = Annotated[str, Path(pattern=r"^STU-[0-9]{3,}$")]
RESTRICTED = "exports restricted for this account pending security review"


@router.post("/class")
def class_export(body: ClassExportRequest, db: Session = Depends(get_db), actor: Actor = Depends(current_actor)):
    """Teacher of the class: student id, display name, official scores — nothing more."""
    try:
        rows = export_service.class_export(db, actor, body.class_id, body.fields, clock.now())
    except export_service.ExportsRestricted:
        raise HTTPException(status_code=403, detail=RESTRICTED)
    except export_service.FieldNotAllowed as exc:
        raise HTTPException(status_code=403, detail=f"fields not allowed in an export: {', '.join(exc.fields)}")
    return {"class_id": body.class_id, "rows": rows}


@router.get("/students/{student_id}/official-record")
def official_record(student_id: StudentId, db: Session = Depends(get_db), actor: Actor = Depends(current_actor)):
    """School admin: the official academic record, downloaded as a file and
    never stored on the server (export-then-erase, 1.17b)."""
    try:
        record = export_service.official_record(db, actor, student_id, clock.now())
    except export_service.ExportsRestricted:
        raise HTTPException(status_code=403, detail=RESTRICTED)
    return JSONResponse(record.__dict__, headers={
        "Content-Disposition": f'attachment; filename="official-record-{student_id}.json"'})
