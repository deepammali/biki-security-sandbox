"""Role-limited exports (feature 18; brief C: an educator attempting to export
unnecessary student information; DESIGN_DECISIONS 1.17b, P7).

- Teacher class export: only the fields in TEACHER_EXPORT_FIELDS, only for a
  class they teach. Asking for any other field (email, age band, answers,
  guardians…) refuses the whole export and records a privacy event.
- School admin official-record export (before erasure, 1.17b): the
  student's official academic record — assessments, scores, dates, class,
  school — and nothing else (no answers, AI conversations or analytics).
- Exports are generated on request and returned directly; nothing is
  written to disk. Each export writes an audit entry (fields and row count,
  no content) and an `export_requested` security event.
"""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.orm import Session

from app.models import AuditLog, SecurityEvent
from app.repositories import audit as audit_repo
from app.repositories import profiles as profile_repo
from app.repositories import security_events as event_repo
from app.repositories import students as student_repo
from app.repositories import submissions as submission_repo
from app.repositories import users as user_repo
from app.services.authz_service import RecordNotFound, authorize
from app.services.policy import Actor, Resource

TEACHER_EXPORT_FIELDS = {"student_id", "display_name", "official_scores"}  # P7


class ExportsRestricted(Exception):
    """Containment (Level 2 I): this account's exports are blocked pending review."""


def _not_restricted(db: Session, actor: Actor) -> None:
    if user_repo.get(db, actor.user_id).exports_restricted:
        raise ExportsRestricted


class FieldNotAllowed(Exception):
    def __init__(self, fields: list[str]):
        self.fields = fields


@dataclass
class OfficialRecord:
    student_id: str
    display_name: str
    school_id: str
    class_id: str
    results: list[dict]


def _record(db: Session, actor: Actor, event_type: str, action: str, target_type: str, target_id: str,
            school_id: str | None, after: dict, now: datetime) -> None:
    event_repo.add(db, SecurityEvent(source="live", observed_at=now, category="privacy",
                                     event_type=event_type, actor_id=actor.user_id,
                                     school_id=school_id, target_ref=f"{target_type}:{target_id}",
                                     observed_count=after.get("rows", 1)))
    if action:
        audit_repo.add(db, AuditLog(occurred_at=now, actor_id=actor.user_id, action=action,
                                    target_type=target_type, target_id=target_id, school_id=school_id,
                                    after=after))
    db.commit()


def class_export(db: Session, actor: Actor, class_id: str, fields: list[str], now: datetime) -> list[dict]:
    _not_restricted(db, actor)
    school_class = profile_repo.get_class(db, class_id)
    if school_class is None:
        raise RecordNotFound
    authorize(db, actor, "export_class_minimal",
              Resource("class", class_id, school_id=school_class.school_id, class_id=class_id), now)
    unnecessary = sorted(set(fields) - TEACHER_EXPORT_FIELDS)
    if unnecessary:
        _record(db, actor, "export_rejected", "", "class", class_id, school_class.school_id,
                {"requested": sorted(set(fields))}, now)
        raise FieldNotAllowed(unnecessary)

    rows = []
    for student in student_repo.list_in_classes(db, [class_id]):
        row = {}
        if "student_id" in fields:
            row["student_id"] = student.user_id
        if "display_name" in fields:
            row["display_name"] = student.display_name
        if "official_scores" in fields:
            row["official_scores"] = [
                {"assessment_id": s.assessment_id, "attempt_no": s.attempt_no, "official_score": s.official_score}
                for s, s_class in submission_repo.list_for_student_with_class(db, student.user_id)
                if s_class == class_id]
        rows.append(row)
    _record(db, actor, "export_requested", "export.class", "class", class_id, school_class.school_id,
            {"fields": sorted(set(fields)), "rows": len(rows)}, now)
    return rows


def official_record(db: Session, actor: Actor, student_id: str, now: datetime) -> OfficialRecord:
    _not_restricted(db, actor)
    student = student_repo.get(db, student_id)
    if student is None:
        raise RecordNotFound
    authorize(db, actor, "export_official_record",
              Resource("student", student_id, school_id=student.school_id, class_id=student.class_id,
                       student_id=student_id), now)
    results = [{"submission_id": s.id, "assessment_id": s.assessment_id, "attempt_no": s.attempt_no,
                "official_score": s.official_score, "submitted_at": s.submitted_at.isoformat(),
                "issuing_school_id": s.school_id}
               for s, _class in submission_repo.list_for_student_with_class(db, student_id)
               if s.school_id == student.school_id]  # only records this school issued
    _record(db, actor, "export_requested", "export.official_record", "student", student_id,
            student.school_id, {"rows": len(results)}, now)
    return OfficialRecord(student.user_id, student.display_name, student.school_id, student.class_id, results)
