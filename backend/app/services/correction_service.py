"""Teacher corrections of official scores (feature 24, DESIGN_DECISIONS 1.19).

- Only a teacher of the assessment's class (correct_mark).
- A reason is required; the new score must fit the assessment's maximum.
- Optimistic concurrency: the teacher sends the version they saw; if the row
  changed meanwhile, nothing is written and the answer is 409, so two
  corrections can never silently overwrite each other.
- In the same transaction: the audit entry keeps the previous score and
  version (provenance), and the year's report is marked stale and queued.
"""

from datetime import datetime

from sqlalchemy.orm import Session

from app.core.academic import academic_year
from app.models import AuditLog, Submission
from app.repositories import assessments as assessment_repo
from app.repositories import audit as audit_repo
from app.repositories import submissions as submission_repo
from app.services import report_service, security_event_service
from app.services.authz_service import RecordNotFound, authorize
from app.services.policy import Actor, Resource


class VersionConflict(Exception):
    """Someone changed the submission after the caller read it."""


class ScoreOutOfRange(Exception):
    pass


def correct(db: Session, actor: Actor, submission_id: str, new_score: int, reason: str,
            expected_version: int, now: datetime) -> Submission:
    found = submission_repo.get_with_class(db, submission_id)
    if found is None:
        raise RecordNotFound
    submission, class_id = found
    authorize(db, actor, "correct_mark",
              Resource("submission", submission.id, school_id=submission.school_id,
                       class_id=class_id, student_id=submission.student_id), now)
    assessment = assessment_repo.get(db, submission.assessment_id)
    if not 0 <= new_score <= assessment.max_score:
        raise ScoreOutOfRange

    before = {"official_score": submission.official_score, "version": submission.version}
    if not submission_repo.update_score_if_version(db, submission.id, expected_version, new_score,
                                                   actor.user_id, now):
        db.rollback()
        security_event_service.record(db, "integrity", "stale_correction", now, actor_id=actor.user_id,
                                      target=f"submission:{submission.id}", school_id=submission.school_id)
        db.commit()
        raise VersionConflict
    audit_repo.add(db, AuditLog(occurred_at=now, actor_id=actor.user_id, action="submission.corrected",
                                target_type="submission", target_id=submission.id,
                                school_id=submission.school_id, reason=reason, before=before,
                                after={"official_score": new_score, "version": expected_version + 1}))
    report_service.mark_stale_and_queue(db, submission.student_id,
                                        academic_year(assessment.published_at), now)
    db.commit()
    db.refresh(submission)
    return submission
