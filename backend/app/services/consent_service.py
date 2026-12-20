"""Guardian consent per purpose (feature 14, DESIGN_DECISIONS 1.22, C10).

- One consent row per verified guardian and child, with three purposes:
  tutoring, assessment_processing, learning_analytics; each pending,
  granted or withdrawn.
- Effective consent for a purpose: granted only if every row has it
  granted; withdrawn if any row has it withdrawn; otherwise pending (C10).
- A guardian states all three purposes on every change (unbundled, explicit
  consent); the first change creates the guardian's row. Until then a newly
  verified guardian has no row and does not change the effective state.
- Every change is an audit entry with before/after, time and the verified
  guardian who made it (1.15: consent history lives in audit_logs).

Effects of a change on queued work and scheduled deletion: retention_service
(feature 16), staged in the same transaction as the consent change.
"""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.orm import Session

from app.models import PURPOSES, AuditLog, Consent, Student
from app.repositories import audit as audit_repo
from app.repositories import consents as consent_repo
from app.repositories import students as student_repo
from app.repositories.ids import next_id
from app.services import retention_service
from app.services.authz_service import RecordNotFound, authorize
from app.services.policy import Actor, Resource


@dataclass
class ConsentView:
    student_id: str
    effective: dict[str, str]
    rows: list[Consent] | None  # per-guardian rows, or None if the caller sees only the effective state


def effective(rows: list[Consent]) -> dict[str, str]:
    result = {}
    for purpose in PURPOSES:
        states = [getattr(row, purpose) for row in rows]
        if states and all(s == "granted" for s in states):
            result[purpose] = "granted"
        elif "withdrawn" in states:
            result[purpose] = "withdrawn"
        else:
            result[purpose] = "pending"
    return result


def allows(db: Session, student_id: str, purpose: str) -> bool:
    """Used before restricted processing (feature 15): is this purpose granted?"""
    return effective(consent_repo.for_student(db, student_id))[purpose] == "granted"


def _student_resource(student: Student) -> Resource:
    return Resource("consent", student.user_id, school_id=student.school_id,
                    class_id=student.class_id, student_id=student.user_id)


def _load_student(db: Session, student_id: str) -> Student:
    student = student_repo.get(db, student_id)
    if student is None:
        raise RecordNotFound
    return student


def view(db: Session, actor: Actor, student_id: str, now: datetime) -> ConsentView:
    student = _load_student(db, student_id)
    authorize(db, actor, "view_consent", _student_resource(student), now)
    rows = consent_repo.for_student(db, student_id)
    if actor.role == "school_admin":
        visible = rows                                              # every guardian's decision
    elif actor.role == "guardian":
        visible = [r for r in rows if r.guardian_id == actor.user_id]  # only their own
    else:
        visible = None                                              # students, teachers: state only (P5)
    return ConsentView(student_id, effective(rows), visible)


def update(db: Session, actor: Actor, student_id: str, states: dict[str, str], now: datetime) -> ConsentView:
    student = _load_student(db, student_id)
    authorize(db, actor, "change_consent", _student_resource(student), now)  # verified child only
    effective_before = effective(consent_repo.for_student(db, student_id))  # before any row is added

    row = consent_repo.get(db, student_id, actor.user_id)
    if row is None:
        row = Consent(id=next_id(db, "CON"), student_id=student_id, guardian_id=actor.user_id,
                      **{p: "pending" for p in PURPOSES}, updated_at=now)
        consent_repo.add(db, row)
    before = {p: getattr(row, p) for p in PURPOSES}
    for purpose in PURPOSES:
        setattr(row, purpose, states[purpose])
    row.updated_at, row.updated_by = now, actor.user_id
    audit_repo.add(db, AuditLog(occurred_at=now, actor_id=actor.user_id, action="consent.changed",
                                target_type="consent", target_id=row.id, school_id=student.school_id,
                                before=before, after=dict(states)))
    db.flush()
    retention_service.on_consent_change(db, student_id, effective_before,
                                        effective(consent_repo.for_student(db, student_id)), now)
    db.commit()
    return view(db, actor, student_id, now)
