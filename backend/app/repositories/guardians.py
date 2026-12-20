"""Queries on guardian links."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import GuardianStudent


def verified_guardian_ids(db: Session, student_id: str) -> list[str]:
    """Guardians whose link to this student has been verified (1.27)."""
    return list(db.scalars(
        select(GuardianStudent.guardian_id)
        .where(GuardianStudent.student_id == student_id, GuardianStudent.verified_at.is_not(None))
        .order_by(GuardianStudent.guardian_id)
    ))
