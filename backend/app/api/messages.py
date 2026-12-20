"""Routes for messaging and safeguarding review (Level 2 G)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query
from sqlalchemy.orm import Session

from app.api.deps import current_actor
from app.api.schemas import MessageOut, ReviewRequest, SafeguardingEventOut, SendMessageRequest
from app.core import clock
from app.core.db import get_db
from app.services import messaging_service
from app.services.policy import Actor

router = APIRouter(tags=["messaging"])


@router.post("/messages", status_code=201, response_model=MessageOut)
def send_message(body: SendMessageRequest, db: Session = Depends(get_db), actor: Actor = Depends(current_actor)):
    """Verified pairs only; any other adult → child attempt is blocked (404)
    and raised for the school's safeguarding review."""
    return messaging_service.send(db, actor, body.recipient_id, body.body, clock.now())


@router.get("/messages", response_model=list[MessageOut])
def my_messages(db: Session = Depends(get_db), actor: Actor = Depends(current_actor)):
    return messaging_service.mine(db, actor)


@router.get("/admin/messages", response_model=list[MessageOut])
def school_messages(student_id: str = Query(pattern=r"^STU-[0-9]{3,}$"), db: Session = Depends(get_db),
                    actor: Actor = Depends(current_actor)):
    """School admin: every message involving one of their students."""
    return messaging_service.for_student(db, actor, student_id, clock.now())


@router.get("/admin/safeguarding", response_model=list[SafeguardingEventOut])
def safeguarding(db: Session = Depends(get_db), actor: Actor = Depends(current_actor)):
    return messaging_service.safeguarding_events(db, actor, clock.now())


@router.post("/admin/safeguarding/{event_id}/review", response_model=SafeguardingEventOut)
def review(event_id: Annotated[int, Path(ge=1)], body: ReviewRequest, db: Session = Depends(get_db),
           actor: Actor = Depends(current_actor)):
    """A person decides; nothing punitive happens automatically."""
    return messaging_service.review(db, actor, event_id, body.outcome, body.notes, clock.now())
