"""Reading student records, scoped by the permission check (feature 9).

Every function follows the same steps (WORKFLOWS.md §9):
1. load the record (missing → RecordNotFound);
2. describe it as a Resource from database facts only;
3. authorize (denied → event recorded + RecordNotFound, i.e. 404).

Which attributes a Resource gets:
- student / report: the student's *current* school and class (reports are
  the student's, 1.29 C13);
- submission: the issuing school and the assessment's class, kept for good
  (1.7), so a transfer never moves old marks to the new school.
"""

from datetime import datetime

from sqlalchemy.orm import Session

from app.models import LearningReport, Student, Submission
from app.repositories import reports as report_repo
from app.repositories import students as student_repo
from app.repositories import submissions as submission_repo
from app.services import break_glass_service
from app.services.authz_service import RecordNotFound, authorize
from app.services.policy import Actor, Resource, can


def _student_resource(student: Student) -> Resource:
    return Resource("student", student.user_id, school_id=student.school_id,
                    class_id=student.class_id, student_id=student.user_id)


def _submission_resource(submission: Submission, class_id: str) -> Resource:
    return Resource("submission", submission.id, school_id=submission.school_id,
                    class_id=class_id, student_id=submission.student_id)


def _report_resource(report: LearningReport, student: Student) -> Resource:
    return Resource("report", report.id, school_id=student.school_id,
                    class_id=student.class_id, student_id=student.user_id)


def _load_student(db: Session, student_id: str) -> Student:
    student = student_repo.get(db, student_id)
    if student is None:
        raise RecordNotFound
    return student


def get_student(db: Session, actor: Actor, student_id: str, now: datetime) -> Student:
    student = _load_student(db, student_id)
    authorize(db, actor, "view_student_profile", _student_resource(student), now)
    break_glass_service.audit_view(db, actor, "student", student.user_id, student.school_id, now)
    return student


def list_students(db: Session, actor: Actor) -> list[Student]:
    """The students this actor may see. The query narrows by scope; every row
    is then re-checked with can() so the list can never exceed the policy."""
    if actor.role == "student":
        candidates = student_repo.list_by_ids(db, [actor.user_id])
    elif actor.role == "teacher":
        candidates = student_repo.list_in_classes(db, actor.class_ids)
    elif actor.role == "guardian":
        candidates = student_repo.list_by_ids(db, actor.child_ids)
    elif actor.role == "school_admin" and actor.school_id:
        candidates = student_repo.list_in_school(db, actor.school_id)
    else:
        candidates = []  # platform admin: no routine access to children
    return [s for s in candidates if can(actor, "view_student_profile", _student_resource(s))]


def list_results(db: Session, actor: Actor, student_id: str, now: datetime) -> list[Submission]:
    """Official scores for one student: only the submissions this actor may see."""
    student = _load_student(db, student_id)
    authorize(db, actor, "view_scores", _student_resource(student), now)
    break_glass_service.audit_view(db, actor, "results", student.user_id, student.school_id, now)
    return [submission for submission, class_id in submission_repo.list_for_student_with_class(db, student_id)
            if can(actor, "view_scores", _submission_resource(submission, class_id))]


def get_submission(db: Session, actor: Actor, submission_id: str, now: datetime) -> Submission:
    """One submission with its answers (guardians may not see answers, P2)."""
    found = submission_repo.get_with_class(db, submission_id)
    if found is None:
        raise RecordNotFound
    submission, class_id = found
    authorize(db, actor, "view_submission_answers", _submission_resource(submission, class_id), now)
    break_glass_service.audit_view(db, actor, "submission", submission.id, submission.school_id, now)
    return submission


def get_report(db: Session, actor: Actor, report_id: str, now: datetime) -> LearningReport:
    report = report_repo.get(db, report_id)
    if report is None:
        raise RecordNotFound
    student = _load_student(db, report.student_id)
    authorize(db, actor, "view_report", _report_resource(report, student), now)
    break_glass_service.audit_view(db, actor, "report", report.id, student.school_id, now)
    return report


def list_reports(db: Session, actor: Actor, student_id: str, now: datetime) -> list[LearningReport]:
    student = _load_student(db, student_id)
    authorize(db, actor, "view_report", _student_resource(student), now)
    break_glass_service.audit_view(db, actor, "reports", student.user_id, student.school_id, now)
    return report_repo.list_for_student(db, student_id)
