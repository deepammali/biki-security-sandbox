"""Erasure (feature 20; DESIGN_DECISIONS 1.17a, 1.17b, P8).

1. A verified guardian requests erasure of their child: audited, and the
   school admins are notified. Nothing is deleted yet.
2. The school admin exports the official record (feature 18).
3. The school admin erases: allowed only if that export happened in the last
   24 hours. In one transaction:
   - delete the child's submissions, learning reports and AI conversations;
   - cancel pending jobs and revoke every session;
   - pseudonymise the account: email and name replaced, password unusable,
     status `erased` (the id stays so audit entries and keys remain valid);
   - audit `erasure.completed` with counts only.
   Consent rows and guardian links stay as proof of lawful processing until
   the shell is purged one year later (feature 21); an erased student is
   invisible to every route.
"""

from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.models import AuditLog
from app.repositories import ai_interactions as ai_repo
from app.repositories import audit as audit_repo
from app.repositories import jobs as job_repo
from app.repositories import profiles as profile_repo
from app.repositories import reports as report_repo
from app.repositories import sessions as session_repo
from app.repositories import students as student_repo
from app.repositories import submissions as submission_repo
from app.repositories import users as user_repo
from app.services import notification_service
from app.services.authz_service import RecordNotFound, authorize
from app.services.policy import Actor, Resource

EXPORT_VALID_FOR = timedelta(hours=24)


class ExportRequired(Exception):
    """Export the official record before erasing (1.17b)."""


def _load(db: Session, actor: Actor, action: str, student_id: str, now: datetime):
    student = student_repo.get(db, student_id)  # erased students are not returned
    if student is None:
        raise RecordNotFound
    authorize(db, actor, action, Resource("student", student_id, school_id=student.school_id,
                                          class_id=student.class_id, student_id=student_id), now)
    return student


def request(db: Session, actor: Actor, student_id: str, reason: str, now: datetime) -> None:
    student = _load(db, actor, "request_erasure", student_id, now)
    audit_repo.add(db, AuditLog(occurred_at=now, actor_id=actor.user_id, action="erasure.requested",
                                target_type="student", target_id=student_id, school_id=student.school_id,
                                reason=reason))
    for admin_id in profile_repo.school_admin_ids(db, student.school_id):
        notification_service.notify(db, admin_id, "erasure_request", student_id, now)
    db.commit()


def erase(db: Session, actor: Actor, student_id: str, reason: str, now: datetime) -> dict[str, int]:
    student = _load(db, actor, "erase_student", student_id, now)
    if audit_repo.latest(db, "export.official_record", student_id, now - EXPORT_VALID_FOR) is None:
        raise ExportRequired

    counts = apply_erasure(db, student_id, now)
    audit_repo.add(db, AuditLog(occurred_at=now, actor_id=actor.user_id, action="erasure.completed",
                                target_type="student", target_id=student_id, school_id=student.school_id,
                                reason=reason, after=counts))
    db.commit()
    return counts


def apply_erasure(db: Session, student_id: str, now: datetime) -> dict[str, int]:
    """The erasure itself (no checks, no commit). Also used to replay an
    erasure after a restore, so a deleted child is never resurrected (5.4)."""
    counts = {
        "submissions": submission_repo.delete_for_student(db, student_id),
        "learning_reports": report_repo.delete_for_student(db, student_id),
        "ai_interactions": ai_repo.delete_for_student(db, student_id),
        "jobs_cancelled": job_repo.cancel_all_pending(db, student_id, now),
        "sessions_revoked": session_repo.revoke_all_for_user(db, student_id, now),
    }
    user = user_repo.get(db, student_id)
    user.email = f"erased-{student_id.lower()}@erased.invalid"
    user.password_hash = "erased"  # not an Argon2 hash: no password can ever match
    user.status = "erased"
    student = profile_repo.student(db, student_id)
    student.display_name = "Erased student"
    student.age_band = "erased"
    return counts
