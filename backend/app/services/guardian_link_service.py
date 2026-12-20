"""Guardian links: claim, then verification by the school (feature 13,
DESIGN_DECISIONS 1.27).

- A guardian claims a child: the link is stored unverified and grants
  nothing (every guardian check needs `verified_at`).
- The claim answer is the same whether or not the student exists or was
  already claimed, so claiming cannot be used to discover student ids.
- The student's school admin verifies (simulated identity check) or rejects
  the claim. Both are audited.
"""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.orm import Session

from app.models import AuditLog, GuardianStudent
from app.repositories import audit as audit_repo
from app.repositories import guardians as link_repo
from app.repositories import students as student_repo
from app.services.authz_service import RecordNotFound, authorize, require_role
from app.services.policy import Actor, Resource


class AlreadyVerified(Exception):
    """A verified link cannot be rejected as if it were a pending claim."""


@dataclass
class PendingClaim:
    guardian_id: str
    student_id: str
    claimed_at: datetime


def _audit(db: Session, actor: Actor, action: str, link: GuardianStudent | tuple[str, str],
           school_id: str, now: datetime) -> None:
    guardian_id, student_id = (link.guardian_id, link.student_id) if isinstance(link, GuardianStudent) else link
    audit_repo.add(db, AuditLog(occurred_at=now, actor_id=actor.user_id, action=action,
                                target_type="guardian_link", target_id=f"{guardian_id}:{student_id}",
                                school_id=school_id))


def claim(db: Session, actor: Actor, student_id: str, now: datetime) -> None:
    require_role(db, actor, "claim_guardian_link", now)
    student = student_repo.get(db, student_id)
    if student is None or link_repo.get_link(db, actor.user_id, student_id) is not None:
        return  # same answer as a new claim: nothing to learn from the response
    link = GuardianStudent(guardian_id=actor.user_id, student_id=student_id, claimed_at=now)
    link_repo.add_link(db, link)
    _audit(db, actor, "guardian_link.claimed", link, student.school_id, now)
    db.commit()


def pending(db: Session, actor: Actor, now: datetime) -> list[PendingClaim]:
    """Claims waiting for this school admin's school."""
    require_role(db, actor, "verify_guardian_link", now)
    return [PendingClaim(link.guardian_id, link.student_id, link.claimed_at)
            for link in link_repo.pending_in_school(db, actor.school_id)]


def _load_for_admin(db: Session, actor: Actor, guardian_id: str, student_id: str,
                    now: datetime) -> tuple[GuardianStudent, str]:
    require_role(db, actor, "verify_guardian_link", now)
    link = link_repo.get_link(db, guardian_id, student_id)
    student = student_repo.get(db, student_id)
    if link is None or student is None:
        raise RecordNotFound
    authorize(db, actor, "verify_guardian_link",
              Resource("guardian_link", f"{guardian_id}:{student_id}", school_id=student.school_id,
                       student_id=student_id), now)
    return link, student.school_id


def verify(db: Session, actor: Actor, guardian_id: str, student_id: str, now: datetime) -> None:
    link, school_id = _load_for_admin(db, actor, guardian_id, student_id, now)
    if link.verified_at is not None:
        return  # already verified: repeating changes nothing
    link_repo.mark_verified(link, actor.user_id, now)
    _audit(db, actor, "guardian_link.verified", link, school_id, now)
    db.commit()


def reject(db: Session, actor: Actor, guardian_id: str, student_id: str, now: datetime) -> None:
    link, school_id = _load_for_admin(db, actor, guardian_id, student_id, now)
    if link.verified_at is not None:
        raise AlreadyVerified
    link_repo.delete_link(db, guardian_id, student_id)
    _audit(db, actor, "guardian_link.rejected", (guardian_id, student_id), school_id, now)
    db.commit()
