"""Replaying the recovery journal onto a restored database (Level 2 J;
INC-012; DESIGN_DECISIONS 1.17e, 5.4).

For every journal entry newer than the backup:
1. verify its HMAC (a forged or edited journal line stops the replay);
2. re-apply its restrictive effect:
   - consent.changed     → the consent row takes the recorded purposes
   - erasure.completed   → the same erasure step as the live system
   - user.disabled       → account disabled, sessions revoked
   - user.role_changed   → role and profile as recorded
   - guardian_link.rejected → the pending claim is removed
   - incident.contained  → exports restricted, sessions revoked
   - purpose_data.deleted → that purpose's data deleted again
Then the blanket steps: revoke every session, mark every report stale and
queue its recompute, and run the retention purge (its rules repair
themselves from dates). The audit trail itself stays as it was in the
backup: the journal is the evidence of what happened after.
"""

from dataclasses import dataclass, field
from datetime import datetime
from types import SimpleNamespace

from sqlalchemy.orm import Session

from app.core import audit_chain
from app.models import PURPOSES, SchoolAdmin, Teacher
from app.repositories import ai_interactions as ai_repo
from app.repositories import consents as consent_repo
from app.repositories import guardians as link_repo
from app.repositories import jobs as job_repo
from app.repositories import profiles as profile_repo
from app.repositories import reports as report_repo
from app.repositories import sessions as session_repo
from app.repositories import users as user_repo
from app.services import purge_service
from app.services.account_service import add_profile
from app.services.erasure_service import apply_erasure


class JournalTampered(Exception):
    def __init__(self, entry_id: int):
        super().__init__(f"journal entry {entry_id} fails its HMAC check")
        self.entry_id = entry_id


@dataclass
class ReplayReport:
    applied: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    sessions_revoked: int = 0
    reports_requeued: int = 0


def verify_line(line: dict) -> bool:
    entry = SimpleNamespace(**{**line, "occurred_at": datetime.fromisoformat(line["occurred_at"])})
    return audit_chain.entry_hash(line["prev_hash"], entry) == line["entry_hash"]


def _apply(db: Session, line: dict, now: datetime) -> bool:
    action, target, after = line["action"], line["target_id"], line["after"] or {}
    if action == "consent.changed":
        consent = consent_repo.get_by_id(db, target)
        if consent is None:
            return False
        for purpose in PURPOSES:
            if purpose in after:
                setattr(consent, purpose, after[purpose])
        return True
    if action == "erasure.completed":
        user = user_repo.get(db, target)
        if user is None:
            return False
        if user.status != "erased":
            apply_erasure(db, target, now)
        return True
    if action in ("user.disabled", "incident.contained"):
        user = user_repo.get(db, target)
        if user is None:
            return False
        if action == "user.disabled" and user.status == "active":
            user.status = "disabled"
        if action == "incident.contained":
            user.exports_restricted = True
        session_repo.revoke_all_for_user(db, target, now)
        return True
    if action == "user.role_changed":
        user = user_repo.get(db, target)
        new_role = after.get("role")
        if user is None or new_role not in ("teacher", "school_admin") or user.role == new_role:
            return user is not None
        school_id = profile_repo.school_of(db, user)
        user.role = new_role
        if new_role == "school_admin":
            profile_repo.remove_teacher(db, user.id)
            add_profile(db, user, SchoolAdmin(user_id=user.id, school_id=school_id))
        else:
            profile_repo.remove_school_admin(db, user.id)
            add_profile(db, user, Teacher(user_id=user.id, school_id=school_id, display_name="(restored)"))
        session_repo.revoke_all_for_user(db, target, now)
        return True
    if action == "guardian_link.rejected":
        guardian_id, student_id = target.split(":", 1)
        link = link_repo.get_link(db, guardian_id, student_id)
        if link is not None and link.verified_at is None:
            link_repo.delete_link(db, guardian_id, student_id)
        return True
    if action == "purpose_data.deleted":
        if after.get("deleted") == "ai_interactions":
            ai_repo.delete_for_student(db, target)
        elif after.get("deleted") == "learning_reports":
            report_repo.delete_for_student(db, target)
        return True
    return False


def replay(db: Session, journal: list[dict], backup_audit_id: int, now: datetime) -> ReplayReport:
    report = ReplayReport()
    newer = [line for line in journal if line["id"] > backup_audit_id]
    for line in newer:  # check everything first: a tampered journal changes nothing
        if not verify_line(line):
            raise JournalTampered(line["id"])
    for line in newer:
        label = f"{line['id']} {line['action']} {line['target_id']}"
        (report.applied if _apply(db, line, now) else report.skipped).append(label)
        db.flush()
    report.sessions_revoked = session_repo.revoke_everything(db, now)
    for student_id, year in report_repo.mark_all_stale(db, now):
        job_repo.enqueue(db, student_id, "recompute_report", "learning_analytics", year, now, now)
        report.reports_requeued += 1
    db.commit()
    purge_service.run(db, now)
    return report
