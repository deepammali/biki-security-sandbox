"""Break-glass: the platform admin's exceptional, justified access to one
child's records (feature 12, DESIGN_DECISIONS 3.10).

- A grant needs a justification and an incident reference.
- It covers one student for 30 minutes, then expires on its own.
- It is read only: PERMISSIONS gives break_glass scope to view actions only.
- The grant is itself an audit entry (append-only), and every record viewed
  under it is audited too (records_service).
- The student's school admins are notified when access starts.
"""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.orm import Session

from app.models import AuditLog
from app.repositories import audit as audit_repo
from app.repositories import profiles as profile_repo
from app.repositories import students as student_repo
from app.services import notification_service
from app.services.authz_service import BREAK_GLASS_DURATION, RecordNotFound, require_role
from app.services.policy import Actor


@dataclass
class Grant:
    student_id: str
    expires_at: datetime


def request_grant(db: Session, actor: Actor, student_id: str, justification: str,
                  incident_ref: str, now: datetime) -> Grant:
    require_role(db, actor, "request_break_glass", now)
    student = student_repo.get(db, student_id)
    if student is None:
        raise RecordNotFound
    expires_at = now + BREAK_GLASS_DURATION
    audit_repo.add(db, AuditLog(
        occurred_at=now, actor_id=actor.user_id, action=audit_repo.BREAK_GLASS_GRANTED,
        target_type="student", target_id=student_id, school_id=student.school_id,
        reason=justification, after={"incident_ref": incident_ref, "expires_at": expires_at.isoformat()}))
    for admin_id in profile_repo.school_admin_ids(db, student.school_id):
        notification_service.notify(db, admin_id, "break_glass_access", student_id, now)
    db.commit()
    return Grant(student_id, expires_at)


def audit_view(db: Session, actor: Actor, kind: str, record_id: str, school_id: str | None,
               now: datetime) -> None:
    """Record that a platform admin viewed a record under a grant."""
    if actor.role != "platform_admin":
        return  # everyone else reaches records through routine scopes
    audit_repo.add(db, AuditLog(occurred_at=now, actor_id=actor.user_id, action="break_glass.viewed",
                                target_type=kind, target_id=record_id, school_id=school_id))
    db.commit()
