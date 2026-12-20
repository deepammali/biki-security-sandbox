"""Routes for the incident view (Level 2 I)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Path
from sqlalchemy.orm import Session

from app.api.deps import current_actor
from app.api.schemas import CloseIncidentRequest, IncidentDetailOut, IncidentOut, TimelineEntry
from app.core import clock
from app.core.db import get_db
from app.services import detection_service
from app.services.policy import Actor

router = APIRouter(prefix="/admin/incidents", tags=["incidents"])

IncidentId = Annotated[int, Path(ge=1)]


@router.get("", response_model=list[IncidentOut])
def incidents(db: Session = Depends(get_db), actor: Actor = Depends(current_actor)):
    """Platform admin: all; school admin: their school's (read only)."""
    return detection_service.listing(db, actor, clock.now())


@router.get("/{incident_id}", response_model=IncidentDetailOut)
def incident(incident_id: IncidentId, db: Session = Depends(get_db), actor: Actor = Depends(current_actor)):
    """The incident plus a reconstructed timeline of the account's events."""
    found, timeline = detection_service.detail(db, actor, incident_id, clock.now())
    return IncidentDetailOut(incident=IncidentOut.model_validate(found),
                             timeline=[TimelineEntry(at=at, kind=k, description=d) for at, k, d in timeline])


@router.post("/{incident_id}/close", response_model=IncidentOut)
def close(incident_id: IncidentId, body: CloseIncidentRequest, db: Session = Depends(get_db),
          actor: Actor = Depends(current_actor)):
    """Platform admin: close after review; optionally lift the export restriction."""
    return detection_service.close(db, actor, incident_id, body.resolution, body.lift_restrictions, clock.now())
