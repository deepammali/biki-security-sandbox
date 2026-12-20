"""Submitting an assessment (features 23, 27; DESIGN_DECISIONS 1.7, 1.9,
1.10, 1.11, 1.23, C12).

Order of checks, all in one transaction:
 1. enrolment: the assessment belongs to the student's current class
    (authorize, then re-read the student row under a lock that also makes
    one student's submissions run one at a time);
 2. retry key: the same key with the same answers returns the stored
    result (no new row); the same key with different answers is a conflict;
 3. the assessment is open (published);
 4. guardian consent for assessment processing; without it the request is
    dropped (nothing stored), an audit entry says so, and the client keeps
    the work locally;
 5. attempt limit (server assigns attempt_no; the database also enforces 1–2);
 6. the score is computed here from the answer keys; the client never sends
    a score (unknown fields are rejected before this code runs);
 7. insert, mark the year's report stale and queue its recompute, commit.
"""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.academic import academic_year
from app.models import AuditLog, Submission
from app.repositories import assessments as assessment_repo
from app.repositories import audit as audit_repo
from app.repositories import students as student_repo
from app.repositories import submissions as submission_repo
from app.repositories.ids import next_id
from app.services import assessment_service, consent_service, report_service, security_event_service
from app.services.authz_service import RecordNotFound, authorize

MAX_ATTEMPTS = 2


class NotOpenYet(Exception):
    pass


class ConsentRequired(Exception):
    pass


class AttemptLimitReached(Exception):
    pass


class RequestConflict(Exception):
    """Same retry key, different answers: a conflicting revision, never applied."""


class UnknownItems(Exception):
    pass


@dataclass
class SubmitResult:
    submission: Submission
    created: bool  # False: a retry of a submission that was already stored


def _integrity_event(db: Session, event_type: str, actor_id: str, target: str, now: datetime) -> None:
    security_event_service.record(db, "integrity", event_type, now, actor_id=actor_id, target=target)
    db.commit()


def _retry_result(db: Session, existing: Submission, assessment_id: str, answers: dict[str, str],
                  now: datetime) -> SubmitResult:
    """A true retry repeats the same assessment AND the same answers (3.17 E6)."""
    if existing.assessment_id != assessment_id or existing.answers != answers:
        _integrity_event(db, "conflicting_submission", existing.student_id, f"submission:{existing.id}", now)
        raise RequestConflict
    return SubmitResult(existing, created=False)


def score(answers: dict[str, str], keys: dict[str, str], points: dict[str, int]) -> int:
    """One item's points for each answer that matches its key (5 x 20 in the seed)."""
    return sum(points[item] for item, answer in answers.items() if keys.get(item) == answer)


def submit(db: Session, actor, assessment_id: str, logical_request_id: str,
           answers: dict[str, str], now: datetime) -> SubmitResult:
    assessment = assessment_service.load(db, assessment_id)
    authorize(db, actor, "submit_assessment", assessment_service.resource(assessment), now)
    student = student_repo.lock_for_submission(db, actor.user_id)
    if student is None or student.class_id != assessment.class_id:
        raise RecordNotFound  # class changed since the session's facts were loaded

    existing = submission_repo.find_by_request(db, actor.user_id, logical_request_id)
    if existing is not None:
        return _retry_result(db, existing, assessment_id, answers, now)

    if assessment.published_at > now:
        raise NotOpenYet

    if not consent_service.allows(db, actor.user_id, "assessment_processing"):
        audit_repo.add(db, AuditLog(occurred_at=now, actor_id=actor.user_id, action="submission.rejected",
                                    target_type="assessment", target_id=assessment_id,
                                    school_id=assessment.school_id,
                                    reason="assessment_processing consent not granted",
                                    after={"logical_request_id": logical_request_id}))
        db.commit()
        raise ConsentRequired

    items = assessment_repo.items(db, assessment_id)
    points = {item.id: item.points for item in items}
    if not set(answers) <= set(points):
        raise UnknownItems
    attempt_no = submission_repo.attempts_used(db, actor.user_id, assessment_id) + 1
    if attempt_no > MAX_ATTEMPTS:
        _integrity_event(db, "attempt_limit_reached", actor.user_id, f"assessment:{assessment_id}", now)
        raise AttemptLimitReached

    submission = Submission(
        id=next_id(db, "SUB"), school_id=assessment.school_id, assessment_id=assessment_id,
        student_id=actor.user_id, attempt_no=attempt_no, logical_request_id=logical_request_id,
        answers=answers, official_score=score(answers, assessment_repo.answer_keys(db, assessment_id), points),
        submitted_at=now, version=1)
    try:
        submission_repo.add(db, submission)
    except IntegrityError:
        # A simultaneous request won the race (same key, or same attempt
        # number). Start again from what is now stored.
        db.rollback()
        existing = submission_repo.find_by_request(db, actor.user_id, logical_request_id)
        if existing is not None:
            return _retry_result(db, existing, assessment_id, answers, now)
        raise AttemptLimitReached
    report_service.mark_stale_and_queue(db, actor.user_id, academic_year(assessment.published_at), now)
    db.commit()
    return SubmitResult(submission, created=True)
