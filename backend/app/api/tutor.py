"""Routes for the mock AI tutor (feature 35)."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path
from sqlalchemy.orm import Session

from app.api.deps import current_actor
from app.api.schemas import AiInteractionOut, TutorRequest
from app.core import clock
from app.core.db import get_db
from app.services import tutor_service
from app.services.policy import Actor

router = APIRouter(tags=["tutor"])

StudentId = Annotated[str, Path(pattern=r"^STU-[0-9]{3,}$")]


@router.post("/tutor", status_code=201, response_model=AiInteractionOut)
def ask_tutor(body: TutorRequest, db: Session = Depends(get_db), actor: Actor = Depends(current_actor)):
    """Students only; needs tutoring consent; 5 per minute, 100 per day."""
    try:
        reply = tutor_service.ask(db, actor, body.message, body.mode, body.conversation_id, clock.now())
    except tutor_service.ConsentRequired:
        raise HTTPException(status_code=403, detail="guardian consent required for tutoring")
    except tutor_service.TutorRateLimited:
        raise HTTPException(status_code=429, detail="too many tutor requests, try again later",
                            headers={"Retry-After": "60"})
    return reply.interaction


@router.get("/students/{student_id}/ai-interactions", response_model=list[AiInteractionOut])
def ai_history(student_id: StudentId, db: Session = Depends(get_db), actor: Actor = Depends(current_actor)):
    return tutor_service.history(db, actor, student_id, clock.now())
