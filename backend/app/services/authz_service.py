"""Applying the permission check to a request (feature 8).

- `load_actor` builds the Actor from the database, once per request.
- `authorize` raises RecordNotFound when the check fails, after recording
  the denial in security_events. The API turns RecordNotFound into 404, the
  same answer as a record that does not exist (DESIGN_DECISIONS 3.5).
- `require_role` is for actions with no specific record: 403.
"""

from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.models import SecurityEvent, User
from app.repositories import audit as audit_repo
from app.repositories import profiles
from app.repositories import security_events as event_repo
from app.services.policy import Actor, Resource, can, role_allows


BREAK_GLASS_DURATION = timedelta(minutes=30)  # DESIGN_DECISIONS 3.10


class RecordNotFound(Exception):
    """The record does not exist, or the caller may not know that it does."""


class Forbidden(Exception):
    """The caller's role may not perform this action at all."""


def load_actor(db: Session, user: User, now: datetime) -> Actor:
    if user.role == "student":
        student = profiles.student(db, user.id)
        return Actor(user.id, user.role, school_id=student.school_id, class_id=student.class_id)
    if user.role == "teacher":
        school_id, class_ids = profiles.teacher_school_and_classes(db, user.id)
        return Actor(user.id, user.role, school_id=school_id, class_ids=frozenset(class_ids))
    if user.role == "guardian":
        return Actor(user.id, user.role, child_ids=frozenset(profiles.verified_child_ids(db, user.id)))
    if user.role == "school_admin":
        return Actor(user.id, user.role, school_id=profiles.school_admin_school(db, user.id))
    # platform_admin: no routine access; only students with an active grant.
    since = now - BREAK_GLASS_DURATION
    return Actor(user.id, user.role,
                 break_glass_student_ids=frozenset(audit_repo.break_glass_targets_since(db, user.id, since)))


def _record_denial(db: Session, actor: Actor, action: str, target: str, now: datetime) -> None:
    event_repo.add(db, SecurityEvent(
        source="live", observed_at=now, category="authorisation", event_type="access_denied",
        actor_id=actor.user_id, school_id=actor.school_id, target_ref=f"{action}:{target}"))
    db.commit()


def authorize(db: Session, actor: Actor, action: str, resource: Resource, now: datetime) -> None:
    """Allow, or record the denial and raise RecordNotFound (→ 404)."""
    if not can(actor, action, resource):
        _record_denial(db, actor, action, f"{resource.kind}:{resource.id}", now)
        raise RecordNotFound


def forbid(db: Session, actor: Actor, action: str, target: str, now: datetime) -> None:
    """A business rule refuses the action (e.g. disabling yourself): record and raise Forbidden."""
    _record_denial(db, actor, action, target, now)
    raise Forbidden


def require_role(db: Session, actor: Actor, action: str, now: datetime) -> None:
    """For actions not tied to one record: record the denial and raise Forbidden (→ 403)."""
    if not role_allows(actor, action):
        _record_denial(db, actor, action, "-", now)
        raise Forbidden
