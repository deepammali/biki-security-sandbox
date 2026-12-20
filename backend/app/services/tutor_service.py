"""Mock AI tutor (feature 35; completes feature 15 for tutoring).

The brief allows a controlled mock and forbids sending data to external AI
services, so replies come from fixed templates and nothing leaves the
sandbox. What the tutor may see and which tools it may use is decided by
ai_context_service (Level 2 part G).

Checks, in order: student asking for themselves → tutoring consent granted
now (else 403, nothing stored) → per-student rate limit (else 429 and an
abuse event) → reply, stored as an ai_interaction.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.models import AiInteraction
from app.repositories import ai_interactions as ai_repo
from app.repositories import students as student_repo
from app.repositories.ids import next_id
from app.services import ai_context_service, break_glass_service, consent_service, security_event_service
from app.services.authz_service import RecordNotFound, authorize, require_role
from app.services.policy import Actor, Resource

PER_MINUTE = 5
PER_DAY = 100

REPLIES = {
    "learn": "Mock tutor: let's break your question into the quantities involved and the law that links them.",
    "challenge": "Mock tutor: try one step on your own first — which force or quantity changes here?",
    "research": "Mock tutor: start from your textbook chapter on this topic and list two facts it gives.",
}


class ConsentRequired(Exception):
    pass


class TutorRateLimited(Exception):
    pass


@dataclass
class TutorReply:
    interaction: AiInteraction


def _own_resource(db: Session, actor: Actor) -> Resource:
    student = student_repo.get(db, actor.user_id)
    if student is None:
        raise RecordNotFound
    return Resource("student", student.user_id, school_id=student.school_id, class_id=student.class_id,
                    student_id=student.user_id)


def ask(db: Session, actor: Actor, message: str, mode: str, conversation_id: str | None,
        now: datetime) -> TutorReply:
    require_role(db, actor, "use_tutor", now)
    target = _own_resource(db, actor)
    authorize(db, actor, "use_tutor", target, now)
    if not consent_service.allows(db, actor.user_id, "tutoring"):
        raise ConsentRequired  # nothing stored: storing the message would itself be processing
    if (ai_repo.count_since(db, actor.user_id, now - timedelta(minutes=1)) >= PER_MINUTE
            or ai_repo.count_since(db, actor.user_id, now - timedelta(days=1)) >= PER_DAY):
        security_event_service.record(db, "abuse", "tutor_rate_limited", now, actor_id=actor.user_id,
                                      school_id=target.school_id)
        db.commit()
        raise TutorRateLimited

    reply = ai_context_service.answer(db, actor, message, REPLIES[mode], now)  # context + tools, own data only
    interaction = AiInteraction(id=next_id(db, "AI"), school_id=target.school_id, student_id=actor.user_id,
                                conversation_id=conversation_id or f"CONV-{uuid.uuid4().hex[:12]}",
                                mode=mode, student_message=message, tutor_message=reply,
                                created_at=now)
    ai_repo.add(db, interaction)
    db.commit()
    return TutorReply(interaction)


def history(db: Session, actor: Actor, student_id: str, now: datetime) -> list[AiInteraction]:
    """A student's own conversations (guardians and teachers: no, P4 / product context;
    platform admin only under break-glass, audited)."""
    student = student_repo.get(db, student_id)
    if student is None:
        raise RecordNotFound
    authorize(db, actor, "view_ai_conversations",
              Resource("student", student_id, school_id=student.school_id, class_id=student.class_id,
                       student_id=student_id), now)
    break_glass_service.audit_view(db, actor, "ai_interactions", student_id, student.school_id, now)
    return ai_repo.list_for_student(db, student_id)
