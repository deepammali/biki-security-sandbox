"""Adult-child messaging and safeguarding (Level 2 G; DESIGN_DECISIONS 5.2;
INC-010).

Allowed pairs only (in either direction):
- a teacher and a student of one of the teacher's classes;
- a verified guardian and their own child.
Everything else between an adult and a child is BLOCKED: the sender gets the
same 404 as for a student who does not exist, a safeguarding event is
opened for the child's school admin(s), and nothing of the message is kept
(minimal evidence: who, which child, when, what kind). No account is
disabled or punished automatically: a person reviews and decides, and may
escalate to the platform admin.
Every message is visible to the child's school admin: nothing between an
adult and a child is hidden.
"""

from datetime import datetime

from sqlalchemy.orm import Session

from app.models import AuditLog, Message, SafeguardingEvent, Student
from app.repositories import audit as audit_repo
from app.repositories import guardians as guardian_repo
from app.repositories import messages as message_repo
from app.repositories import profiles as profile_repo
from app.repositories import students as student_repo
from app.repositories import users as user_repo
from app.repositories.ids import next_id
from app.services import notification_service, security_event_service
from app.services.authz_service import RecordNotFound, authorize, require_role
from app.services.policy import Actor, Resource

ADULT_ROLES = {"teacher", "guardian", "school_admin", "platform_admin"}


class InvalidReview(Exception):
    pass


def _allowed(db: Session, actor: Actor, other_id: str, other_role: str) -> Student | None:
    """The child of an allowed pair, or None if the pair is not allowed."""
    if actor.role == "teacher" and other_role == "student":
        student = student_repo.get(db, other_id)
        return student if student and student.class_id in actor.class_ids else None
    if actor.role == "guardian" and other_role == "student":
        return student_repo.get(db, other_id) if other_id in actor.child_ids else None
    if actor.role == "student" and other_role in ("teacher", "guardian"):
        me = student_repo.get(db, actor.user_id)
        if other_role == "teacher" and me and profile_repo.teacher_has_class(db, other_id, me.class_id):
            return me
        if other_role == "guardian" and other_id in guardian_repo.verified_guardian_ids(db, actor.user_id):
            return me
    return None


def _block(db: Session, actor: Actor, student: Student, now: datetime) -> None:
    message_repo.add_event(db, SafeguardingEvent(occurred_at=now, kind="blocked_contact", actor_id=actor.user_id,
                                                 student_id=student.user_id, school_id=student.school_id))
    security_event_service.record(db, "authorisation", "contact_blocked", now, actor_id=actor.user_id,
                                  target=f"student:{student.user_id}", school_id=student.school_id)
    for admin_id in profile_repo.school_admin_ids(db, student.school_id):
        notification_service.notify(db, admin_id, "safeguarding_alert", student.user_id, now)
    db.commit()


def send(db: Session, actor: Actor, recipient_id: str, body: str, now: datetime) -> Message:
    recipient = user_repo.get(db, recipient_id)
    if recipient is None or recipient.status != "active" or recipient.id == actor.user_id:
        raise RecordNotFound
    child = _allowed(db, actor, recipient.id, recipient.role)
    if child is None:
        if actor.role in ADULT_ROLES and recipient.role == "student":
            target = student_repo.get(db, recipient.id)
            if target is not None:
                _block(db, actor, target, now)  # an adult trying to reach a child outside the rules
        raise RecordNotFound  # same answer as "no such person"
    message = Message(id=next_id(db, "MSG"), school_id=child.school_id, student_id=child.user_id,
                      sender_id=actor.user_id, recipient_id=recipient.id, body=body, created_at=now)
    message_repo.add(db, message)
    db.commit()
    return message


def mine(db: Session, actor: Actor) -> list[Message]:
    return message_repo.for_user(db, actor.user_id)


def for_student(db: Session, actor: Actor, student_id: str, now: datetime) -> list[Message]:
    """School admin view: every message involving one of their students."""
    student = student_repo.get(db, student_id)
    if student is None:
        raise RecordNotFound
    authorize(db, actor, "view_school_messages", Resource("student", student_id, school_id=student.school_id,
                                                          class_id=student.class_id, student_id=student_id), now)
    return message_repo.for_student(db, student_id)


def safeguarding_events(db: Session, actor: Actor, now: datetime) -> list[SafeguardingEvent]:
    if actor.role == "platform_admin":
        require_role(db, actor, "view_safeguarding", now)
        return message_repo.escalated_events(db)  # only what a school escalated
    require_role(db, actor, "review_safeguarding", now)
    return message_repo.events_for_school(db, actor.school_id)


def review(db: Session, actor: Actor, event_id: int, outcome: str, notes: str, now: datetime) -> SafeguardingEvent:
    """A person decides: `reviewed` (closed) or `escalated` (to the platform admin)."""
    event = message_repo.get_event(db, event_id)
    if event is None:
        raise RecordNotFound
    authorize(db, actor, "review_safeguarding", Resource("safeguarding_event", str(event_id),
                                                         school_id=event.school_id), now)
    if outcome not in ("reviewed", "escalated"):
        raise InvalidReview
    before = event.status
    event.status, event.notes, event.reviewed_by, event.reviewed_at = outcome, notes, actor.user_id, now
    audit_repo.add(db, AuditLog(occurred_at=now, actor_id=actor.user_id, action="safeguarding.reviewed",
                                target_type="safeguarding_event", target_id=str(event_id),
                                school_id=event.school_id, reason=notes,
                                before={"status": before}, after={"status": outcome}))
    if outcome == "escalated":
        for admin_id in message_repo.platform_admin_ids(db):
            notification_service.notify(db, admin_id, "safeguarding_alert", event.student_id, now)
    db.commit()
    return event
