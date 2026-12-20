"""What a consent withdrawal does over time (feature 16; DESIGN_DECISIONS
1.17c, 1.23).

On the change itself (same transaction as the consent update):
- a purpose that stops being effectively granted: its pending work is
  cancelled at once, and, for tutoring and learning analytics, a deletion is
  scheduled 90 days later with a guardian notice 48 hours before it;
- a purpose that becomes granted again: those scheduled deletions are
  cancelled, and stale reports are queued for recomputation.

Assessment data is never auto-deleted: official scores are the school's
record and leave only through export-then-erase (1.17b).

Active sessions need nothing special: consent is read from the database on
every protected action, never stored in the session.
"""

from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.models import AuditLog
from app.repositories import ai_interactions as ai_repo
from app.repositories import audit as audit_repo
from app.repositories import guardians as guardian_repo
from app.repositories import jobs as job_repo
from app.repositories import reports as report_repo
from app.services import notification_service

DELETION_DELAY = timedelta(days=90)   # assumption: the documents give no period (1.17c)
NOTICE_BEFORE = timedelta(hours=48)   # reference: DPDP Rule 8 pre-deletion notice
DELETABLE = {"tutoring", "learning_analytics"}
WORK_KINDS = ("recompute_report",)
DELETION_KINDS = ("deletion_notice", "delete_purpose_data")


def on_consent_change(db: Session, student_id: str, before: dict[str, str], after: dict[str, str],
                      now: datetime) -> None:
    """Stage the effects of an effective-consent change (caller commits)."""
    for purpose, old in before.items():
        new = after[purpose]
        if old == "granted" and new != "granted":
            job_repo.cancel_pending(db, student_id, purpose, WORK_KINDS, now)
            if purpose in DELETABLE:
                deletion_at = now + DELETION_DELAY
                job_repo.enqueue(db, student_id, "deletion_notice", purpose, None, deletion_at - NOTICE_BEFORE, now)
                job_repo.enqueue(db, student_id, "delete_purpose_data", purpose, None, deletion_at, now)
        elif old != "granted" and new == "granted":
            job_repo.cancel_pending(db, student_id, purpose, DELETION_KINDS, now)
            if purpose == "learning_analytics":
                for year in report_repo.stale_years(db, student_id):
                    job_repo.enqueue(db, student_id, "recompute_report", purpose, year, now, now)


def send_deletion_notice(db: Session, student_id: str, now: datetime) -> None:
    for guardian_id in guardian_repo.verified_guardian_ids(db, student_id):
        notification_service.notify(db, guardian_id, "deletion_notice", student_id, now)


def delete_purpose_data(db: Session, student_id: str, purpose: str, now: datetime) -> int:
    """Delete the data a withdrawn purpose produced; the audit entry keeps
    only what was deleted and how much (pseudonymous proof, 1.17a)."""
    if purpose == "tutoring":
        count = ai_repo.delete_for_student(db, student_id)
        what = "ai_interactions"
    elif purpose == "learning_analytics":
        count = report_repo.delete_for_student(db, student_id)
        what = "learning_reports"
    else:
        return 0
    audit_repo.add(db, AuditLog(occurred_at=now, actor_id=None, action="purpose_data.deleted",
                                target_type="student", target_id=student_id,
                                reason=f"{purpose} consent withdrawn for 90 days",
                                after={"deleted": what, "rows": count}))
    return count
