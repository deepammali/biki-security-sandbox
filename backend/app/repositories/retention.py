"""Bulk deletes for the retention purge (DESIGN_DECISIONS 1.17d).
Each returns how many rows it removed."""

from datetime import datetime

from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from app.models import AiInteraction, AuditLog, Consent, GuardianStudent, Job, Notification, AuthSession


def old_sessions(db: Session, before: datetime) -> int:
    return db.execute(delete(AuthSession).where(
        or_(AuthSession.expires_at < before, AuthSession.revoked_at < before))).rowcount


def finished_jobs(db: Session, before: datetime) -> int:
    return db.execute(delete(Job).where(Job.status.in_(("done", "cancelled", "failed")),
                                        Job.updated_at < before)).rowcount


def old_notifications(db: Session, before: datetime) -> int:
    return db.execute(delete(Notification).where(Notification.created_at < before)).rowcount


def stale_unverified_claims(db: Session, before: datetime) -> int:
    return db.execute(delete(GuardianStudent).where(GuardianStudent.verified_at.is_(None),
                                                    GuardianStudent.claimed_at < before)).rowcount


def ai_interactions_before(db: Session, before: datetime) -> int:
    return db.execute(delete(AiInteraction).where(AiInteraction.created_at < before)).rowcount


def students_erased_before(db: Session, before: datetime) -> list[str]:
    return list(db.scalars(select(AuditLog.target_id).where(AuditLog.action == "erasure.completed",
                                                            AuditLog.occurred_at < before)))


def erasure_proof(db: Session, student_ids: list[str]) -> int:
    """Consent rows, then the guardian links they reference (foreign key order)."""
    if not student_ids:
        return 0
    consents = db.execute(delete(Consent).where(Consent.student_id.in_(student_ids))).rowcount
    links = db.execute(delete(GuardianStudent).where(GuardianStudent.student_id.in_(student_ids))).rowcount
    return consents + links
