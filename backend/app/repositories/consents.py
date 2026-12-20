"""Queries on consent rows (one per verified guardian and child)."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Consent


def for_student(db: Session, student_id: str) -> list[Consent]:
    return list(db.scalars(select(Consent).where(Consent.student_id == student_id)
                           .order_by(Consent.guardian_id)))


def get(db: Session, student_id: str, guardian_id: str) -> Consent | None:
    return db.scalars(select(Consent).where(Consent.student_id == student_id,
                                            Consent.guardian_id == guardian_id)).first()


def add(db: Session, consent: Consent) -> None:
    db.add(consent)


def get_by_id(db: Session, consent_id: str) -> Consent | None:
    return db.get(Consent, consent_id)
