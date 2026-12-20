"""Guardian summary (feature 17; product context: guardians see approved
summaries of their linked children, not raw private AI conversations).

For each verified child: name, class, yearly reports (with staleness),
official scores per attempt, and effective consent. Built from the same
authorised reads as the individual routes, so it can never show more.
No AI conversation content is included.
"""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.orm import Session

from app.models import LearningReport, Student, Submission
from app.services import consent_service, records_service
from app.services.authz_service import require_role
from app.services.policy import Actor


@dataclass
class ChildSummary:
    student: Student
    reports: list[LearningReport]
    results: list[Submission]
    consent: dict[str, str]


def for_guardian(db: Session, actor: Actor, now: datetime) -> list[ChildSummary]:
    require_role(db, actor, "view_guardian_summary", now)  # guardians only
    children = records_service.list_students(db, actor)  # verified children only
    return [ChildSummary(student=child,
                         reports=records_service.list_reports(db, actor, child.user_id, now),
                         results=records_service.list_results(db, actor, child.user_id, now),
                         consent=consent_service.view(db, actor, child.user_id, now).effective)
            for child in children]
